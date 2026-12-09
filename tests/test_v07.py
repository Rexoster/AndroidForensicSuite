import unittest, tempfile, json, subprocess, os, base64
from pathlib import Path
from unittest.mock import patch
import setup_core as S, evidence

class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
    def test_fixed_ids(self):
        self.assertEqual(S.command('adb'),['winget','install','--id','Google.PlatformTools','--exact','--source','winget','--interactive'])
        for key in S.PACKAGES:
            self.assertNotIn('--ignore-security-hash',S.command(key)); self.assertNotIn('--accept-package-agreements',S.command(key))
        with self.assertRaises(KeyError): S.command('unknown')
    def test_install_path_and_code(self):
        with patch('setup_core.locate',return_value='some.exe'),patch('setup_core.refresh_path'):
            result=S.install_package('adb',lambda args,check:subprocess.CompletedProcess(args,0))
        self.assertEqual(result['estado'],'localizado'); self.assertEqual(result['codigo'],0)
    def test_failure_not_ready(self):
        with patch('setup_core.locate',return_value=''),patch('setup_core.refresh_path'):
            result=S.install_package('photorec',lambda args,check:subprocess.CompletedProcess(args,1))
        self.assertEqual(result['estado'],'no_localizado');self.assertEqual(result['codigo'],1)
    def test_find_package(self):
        base=self.root/'Microsoft'/'WinGet'/'Packages'/'CGSecurity.TestDisk_Microsoft.Winget.Source'/'testdisk';base.mkdir(parents=True); exe=base/'photorec_win.exe';exe.touch()
        self.assertEqual(S.locate('photorec',self.root,False),str(exe.resolve())); self.assertEqual(S.locate('adb',self.root,False),'')
    def test_config(self):
        p=self.root/'ffprobe.exe';p.touch(); config=self.root/'motores.json';S.save_config(config,{'ffprobe':str(p),'unknown':str(p),'adb':'relative.exe','tsk':str(self.root)})
        self.assertEqual(S.load_config(config),{'ffprobe':str(p),'tsk':str(self.root)})
        p.unlink(); self.assertNotIn('ffprobe',S.load_config(config));config.write_text('broken');self.assertEqual(S.load_config(config),{})
    def test_copy(self):
        src=self.root/'src';src.mkdir(); dest=self.root/'dest';
        for f in S.FILES:(src/f).write_text(f)
        (src/'private.txt').write_text('do not copy');S.copy_app(src,dest);self.assertTrue((dest/'app.py').exists());self.assertFalse((dest/'private.txt').exists())
        with self.assertRaises(ValueError): S.copy_app(src,src/'sub')
    def test_shortcut_command(self):
        def fake(args,env,check):
            self.assertEqual(args[:4],['powershell.exe','-NoProfile','-NonInteractive','-Command']);self.assertEqual(env['AFS_INSTALL_DIR'],str(self.root));self.assertTrue(check);self.assertNotIn(str(self.root),args[-1]);self.assertNotIn('ExecutionPolicy',args)
        S.desktop_shortcut(self.root,fake)
    def test_png_preview(self):
        p=self.root/'sample.png'; p.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jX1sAAAAASUVORK5CYII='));self.assertEqual(evidence.image_preview_data(self.root,p.name)[1:],('png',1,1))
        with self.assertRaises(ValueError): evidence.image_preview_data(self.root,p.name,max_bytes=4)
    def test_reject_dimensions_and_format(self):
        p=self.root/'a.gif';p.write_bytes(b'GIF89a'+b'\xff\xff\xff\xff'+b'\0'*3)
        with self.assertRaises(ValueError): evidence.image_preview_data(self.root,p.name)
        p.write_bytes(b'unknown')
        with self.assertRaises(ValueError): evidence.image_preview_data(self.root,p.name)
    def test_preview_no_traversal(self):
        with self.assertRaises(ValueError): evidence.image_preview_data(self.root,'../outside.png')
