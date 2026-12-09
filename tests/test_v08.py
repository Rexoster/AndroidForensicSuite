import unittest, tempfile, zipfile, hashlib, io, subprocess, sys
from unittest.mock import patch
from pathlib import Path
import dependencies as d, evidence, setup_core as core

class DependenciesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
    def test_skip_installed(self):
        with patch('dependencies.locate',return_value='existing.exe'),patch('setup_core.install_package') as install:
            self.assertEqual(d.ensure('adb',{},self.root)['estado'],'ya_localizado'); install.assert_not_called()
    def test_tsk_require_suite(self):
        for n in ('mmls','fsstat'): (self.root/(n+'.exe')).touch()
        self.assertFalse(d.locate_archive('tsk',self.root)); (self.root/'fls.exe').touch(); self.assertEqual(d.locate_archive('tsk',self.root),str(self.root.resolve()))
    def test_archive_lookup(self):
        p=self.root/'tools'/'fqlite'/'revision';p.mkdir(parents=True); (p/'fqlite-1.jar').touch();self.assertFalse(d.locate('fqlite',{},self.root)); j=p/'fqlite-headless-5.4.jar';j.touch();self.assertEqual(d.locate('fqlite',{},self.root),str(j.resolve()))
    def test_release_validation(self):
        a={'name':'sleuthkit-4.15.0-win32.zip','browser_download_url':'https://github.com/sleuthkit/sleuthkit/releases/download/tag/sleuthkit-4.15.0-win32.zip','digest':'sha256:'+'a'*64,'size':17}
        self.assertEqual(d.asset_for('tsk',{'assets':[a]})[1:],('a'*64,17))
        for key,value in [('digest',None),('browser_download_url','https://example.com/a.zip'),('size',d.LIMIT+1)]:
            with self.assertRaises(ValueError):d.asset_for('tsk',{'assets':[dict(a,**{key:value})]})
    def test_aleapp_arch(self):
        base={'browser_download_url':'https://github.com/abrignoni/ALEAPP/releases/download/tag/test.zip','digest':'sha256:'+'1'*64,'size':12}
        with self.assertRaises(ValueError):d.asset_for('aleapp',{'assets':[dict(base,name='ALEAPP-windows-arm64-portable.zip')]},'x64')
        self.assertEqual(d.asset_for('aleapp',{'assets':[dict(base,name='ALEAPP-windows-arm64-portable.zip')]},'arm64')[2],12)
    def test_zip_normal(self):
        p=self.root/'a.zip';
        with zipfile.ZipFile(p,'w') as z:z.writestr('bin/tool.exe',b'123')
        d.extract_safe(p,self.root/'out');self.assertEqual((self.root/'out/bin/tool.exe').read_bytes(),b'123')
    def test_zip_bad(self):
        for i,name in enumerate(('../escape','/absolute','C:/bad','dir\\..\\bad','dir/NUL.txt','dir/a.')):
            p=self.root/f'{i}.zip'
            with zipfile.ZipFile(p,'w') as z:z.writestr(name,b'1')
            with self.assertRaises(ValueError):d.extract_safe(p,self.root/f'out{i}')
    def test_zip_symlink(self):
        p=self.root/'a.zip'; zinfo=zipfile.ZipInfo('link');zinfo.create_system=3;zinfo.external_attr=0o120777<<16
        with zipfile.ZipFile(p,'w') as z:z.writestr(zinfo,'/etc/passwd')
        with self.assertRaises(ValueError):d.extract_safe(p,self.root/'out')
    def test_zip_duplicates(self):
        p=self.root/'a.zip'
        with zipfile.ZipFile(p,'w') as z:z.writestr('a.txt','a');z.writestr('A.TXT','b')
        with self.assertRaises(ValueError):d.extract_safe(p,self.root/'out')
    def test_download_hash(self):
        class Resp(io.BytesIO):
            def geturl(self):return 'https://github.com/foo'
        with patch('dependencies.request',return_value=Resp(b'abc')): d.download('https://github.com/foo',hashlib.sha256(b'abc').hexdigest(),3,self.root/'ok')
        with patch('dependencies.request',return_value=Resp(b'abc')):
            with self.assertRaises(ValueError): d.download('https://github.com/foo','0'*64,3,self.root/'bad')
    def test_java_version(self):
        def fake(args,**kwargs):return subprocess.CompletedProcess(args,0,'','openjdk version "21.0.1"')
        self.assertTrue(d.java_ok('java',fake))
        def old(args,**kwargs):return subprocess.CompletedProcess(args,0,'','java version "1.8.0"')
        self.assertFalse(d.java_ok('java',old))
    def test_prior_config(self):
        p=self.root/'adb.exe';p.touch(); core.save_config(self.root/'v0.7'/'motores.json',{'adb':str(p)});self.assertEqual(d.previous_config(self.root)['adb'],str(p))
    def test_jpeg_webp_preview(self):
        try:from PIL import Image
        except ImportError:self.skipTest('Pillow opcional')
        for fmt in ('JPEG','WEBP'):
            p=self.root/(fmt+'.img'); Image.new('RGB',(800,600),'blue').save(p,format=fmt);before=p.read_bytes(); im,w,h=evidence.pillow_preview(self.root,p.name);self.assertEqual((w,h),(800,600));self.assertLessEqual(im.width,720);self.assertEqual(p.read_bytes(),before)
            with self.assertRaises(ValueError):evidence.pillow_preview(self.root,p.name,max_pixels=1)
    def test_module_hashed_install(self):
        meta={'urls':[{'packagetype':'bdist_wheel','digests':{'sha256':'1'*64}},{'packagetype':'sdist','digests':{'sha256':'2'*64}}]}
        calls=[]
        def run(args,check):
            calls.append(args)
            if '-r' in args:
                req=Path(args[args.index('-r')+1]).read_text();self.assertIn('1'*64,req);self.assertNotIn('2'*64,req);self.assertIn('--require-hashes',args);self.assertIn('--only-binary=:all:',args)
            return subprocess.CompletedProcess(args,0)
        with patch('dependencies.read_json',return_value=meta):d.install_module('pyewf',lambda _:None,run)
        self.assertEqual(len(calls),2)
    def test_missing_java(self):
        with patch('dependencies.locate',return_value=''),patch('setup_core.install_package',return_value={'codigo':1}),patch('dependencies.install_archive') as archive:
            with self.assertRaises(RuntimeError):d.ensure('fqlite',{},self.root)
            archive.assert_not_called()
