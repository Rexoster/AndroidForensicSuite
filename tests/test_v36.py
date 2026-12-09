import hashlib, os, tempfile, unittest, zipfile, json
from pathlib import Path
from unittest.mock import patch
import trust_review as T, dependencies as D, setup_core as C, updater as U

class SecurityReview(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_passive_no_child_no_import(self):
        tool=self.root/'java.exe';tool.write_bytes(b'not executable')
        with patch('subprocess.run',side_effect=AssertionError('child')),patch('subprocess.Popen',side_effect=AssertionError('child')),patch.object(D,'java_ok',side_effect=AssertionError('java')),patch.object(D.importlib,'import_module',side_effect=AssertionError('import')):
            r=T.inventory({'java':str(tool)},self.root)
        self.assertEqual(r['java']['estado'],'solo_localizado');self.assertTrue(Path(r['java']['ruta']).samefile(tool));self.assertNotIn('verificado',[x['estado'] for x in r.values()])
    def test_passive_ignores_relative_path(self):
        tool=self.root/'adb.exe';tool.write_bytes(b'x')
        with patch.dict(os.environ,{'PATH':'.','LOCALAPPDATA':str(self.root),'ANDROID_HOME':'','ANDROID_SDK_ROOT':''}):
            self.assertEqual(T.locate_passive('adb',{},self.root),'')
    def test_reject_symlink(self):
        p=self.root/'original';p.write_bytes(b'x');q=self.root/'link';q.symlink_to(p)
        with self.assertRaises(ValueError):T.digest_file(q)
    def test_digest_match_is_not_signature(self):
        p=self.root/'test.zip';p.write_bytes(b'example');r=T.review('adb',p,'fixture',hashlib.sha256(b'example').hexdigest());self.assertEqual(r['estado'],'coincide');self.assertEqual(r['firma_digital'],'no_comprobada');self.assertEqual(r['antivirus'],'no_comprobado');self.assertEqual(T.review('adb',p,'fixture','0'*64)['estado'],'rechazado')
    def test_digest_required(self):
        p=self.root/'test.zip';p.write_bytes(b'example')
        with self.assertRaises(ValueError):T.review('adb',p,'','0'*64)
        with self.assertRaises(ValueError):T.review('adb',p,'1','bad')
    def test_exact_hosts(self):
        for url in ('https://api.github.com/repos/a/b','https://release-assets.githubusercontent.com/a','https://files.pythonhosted.org/a'):
            self.assertEqual(T.check_url(url),url)
        for url in ('http://github.com/a','https://github.com.evil.test/a','https://github.com@evil.test/a','https://evil.test/a','https://github.com:8080/a','file:///tmp/a','https://user@github.com/a'):
            with self.assertRaises(ValueError):T.check_url(url)
    def test_redirect_blocks_unapproved_host_before_request(self):
        import urllib.request
        handler=D.TrustedRedirect()
        with self.assertRaises(ValueError):handler.redirect_request(urllib.request.Request('https://github.com/a'),None,302,'',{},'https://evil.test/target')
    def test_update_rejects_bad_digest_before_execution(self):
        p=self.root/'bad.afsupdate';p.write_bytes(b'not zip')
        with patch('updater.apply') as apply:
            with self.assertRaises(ValueError):U.apply_reviewed(self.root,p,'0'*64)
            apply.assert_not_called()
    def test_update_uses_verified_snapshot(self):
        p=self.root/'test.afsupdate';p.write_bytes(b'dummy')
        def inspect(root,package,**kwargs):
            self.assertNotEqual(package,p);self.assertEqual(package.read_bytes(),b'dummy');return {'ok':True}
        with patch('updater.apply',side_effect=inspect):self.assertEqual(U.apply_reviewed(self.root,p,hashlib.sha256(b'dummy').hexdigest()),{'ok':True})
    def test_setup_scripts_suspend(self):
        for name in ('Instalar_cifrado.bat',):
            text=(Path(C.__file__).parent/name).read_text().lower()
            self.assertNotIn('winget',text);self.assertNotIn('pip ',text);self.assertNotIn('powershell',text);self.assertIn('instalar.bat',text)
    def test_packaging(self):
        self.assertIn('trust_review.py',C.FILES);self.assertIn('SEGURIDAD.md',C.FILES);self.assertTrue(U.valid_name('SEGURIDAD.md'))
