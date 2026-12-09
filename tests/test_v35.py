import hashlib,json,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import updater as U, setup_core

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'installed';self.root.mkdir()
        for n,b in {'app.py':b'# old app\n','engine.py':b"VERSION = '0.34.0'\n",'setup_core.py':b"FILES = ('app.py','engine.py','setup_core.py')\n",'motores.json':b'{"preserve":true}','test.afsproj':b'project','instalacion.json':b'config'}.items():(self.root/n).write_bytes(b)
        self.package=Path(self.tmp.name)/'update.afsupdate'
    def make(self,extra=None,version='0.35.0',bad=False):
        files={'app.py':b'# new app\n','engine.py':f"VERSION = '{version}'\n".encode(),'setup_core.py':b'# new setup\n','updater.py':b'# new updater\n','update_ui.py':b'# new UI\n'};files.update(extra or {})
        m={'format':U.FORMAT,'version':version,'minimum':'0.34.0','files':{n:hashlib.sha256(b).hexdigest() for n,b in files.items()}}
        if bad:m['files']['app.py']='0'*64
        with zipfile.ZipFile(self.package,'w') as z:
            z.writestr('manifest.json',json.dumps(m));
            for n,b in files.items():z.writestr(n,b)
    def test_update_restore(self):
        self.make();r=U.apply(self.root,self.package,check=lambda _:None);self.assertEqual(r['state'],'committed');self.assertEqual(U.installed_version(self.root),'0.35.0');self.assertEqual((self.root/'motores.json').read_bytes(),b'{"preserve":true}');self.assertEqual((self.root/'test.afsproj').read_bytes(),b'project');self.assertEqual((self.root/'instalacion.json').read_bytes(),b'config');U.rollback(self.root);self.assertEqual(U.installed_version(self.root),'0.34.0');self.assertFalse((self.root/'update_ui.py').exists())
    def test_bad_hash(self):
        self.make(bad=True)
        with self.assertRaises(ValueError):U.apply(self.root,self.package,check=lambda _:None)
        self.assertEqual(U.installed_version(self.root),'0.34.0')
    def test_bad_path(self):
        for name in ('../outside.py','motores.json','case.afsproj','tests/../../a.py','NUL.py'):
            self.make({name:b'x'})
            with self.assertRaises(ValueError):U.read_package(self.package)
    def test_no_downgrade(self):
        self.make(version='0.34.0')
        with self.assertRaises(ValueError):U.apply(self.root,self.package,check=lambda _:None)
    def test_rollback_on_smoke_failure(self):
        self.make()
        def check(root):
            if root.samefile(self.root):raise RuntimeError('test failure')
        with self.assertRaises(RuntimeError):U.apply(self.root,self.package,check=check)
        self.assertEqual(U.installed_version(self.root),'0.34.0');self.assertEqual(U.current(self.root)['state'],'rolled_back');self.assertFalse((self.root/'update_ui.py').exists())
    def test_interruption_recovery(self):
        self.make();U.apply(self.root,self.package,check=lambda _:None);state=U.current(self.root);state['state']='applying';U.write_json(self.root/U.META/'current.json',state);self.assertTrue(U.pending(self.root));U.rollback(self.root);self.assertFalse(U.pending(self.root));self.assertEqual(U.installed_version(self.root),'0.34.0')
    def test_lock(self):
        self.make()
        with U.program_lock(self.root):
            with self.assertRaises(RuntimeError):U.apply(self.root,self.package,check=lambda _:None)
    def test_corrupt_backup_rejected(self):
        self.make();state=U.apply(self.root,self.package,check=lambda _:None);(self.root/U.META/state['id']/'old'/'engine.py').write_bytes(b'bad')
        with self.assertRaises(ValueError):U.rollback(self.root)
        self.assertEqual(U.installed_version(self.root),'0.35.0')
    def test_symlink(self):
        self.make();p=self.root/'update_ui.py';other=Path(self.tmp.name)/'outside';other.write_bytes(b'untouched')
        try:p.symlink_to(other)
        except OSError:self.skipTest('symlink unavailable')
        with self.assertRaises(ValueError):U.apply(self.root,self.package,check=lambda _:None)
        self.assertEqual(other.read_bytes(),b'untouched')
    def test_preserve_unknown_program_file(self):
        self.make({'custom.py':b'# updated'})
        (self.root/'custom.py').write_bytes(b'# user file')
        with self.assertRaises(ValueError):U.apply(self.root,self.package,check=lambda _:None)
        self.assertEqual((self.root/'custom.py').read_bytes(),b'# user file')
    def test_installer(self):
        for name in ('updater.py','update_ui.py','Actualizar.bat'):self.assertIn(name,setup_core.FILES)
