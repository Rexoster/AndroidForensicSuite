import base64, json, tempfile, unittest, zipfile, shutil
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as S
from cryptography.exceptions import InvalidSignature
import runtime_update as R

class SignedRuntime(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.repo='owner/afs';self.k=Ed25519PrivateKey.generate();self.pub=self.k.public_key().public_bytes(S.Encoding.Raw,S.PublicFormat.Raw).hex();(self.root/'versions').mkdir()
        self.old=self.root/'versions/v0.40.0';self.old.mkdir();(self.old/'_internal').mkdir();(self.old/R.EXE).write_bytes(b'old exe');(self.old/'_internal/same.dll').write_bytes(b'same');(self.old/'_internal/obsolete.dll').write_bytes(b'old dll');self.oldraw=self.manifest(self.old,'0.40.0');(self.old/R.MANIFEST).write_bytes(self.oldraw)
        R.updater.write_json(self.root/'active.json',{'active':'0.40.0','highest':'0.40.0','previous':None});(self.root/'motores.json').write_text('keep');self.new=self.root/'candidate';self.new.mkdir();(self.new/'_internal').mkdir();(self.new/R.EXE).write_bytes(b'new exe');(self.new/'_internal/same.dll').write_bytes(b'same');(self.new/'_internal/new.dll').write_bytes(b'new');self.raw=self.manifest(self.new,'0.41.0','0.40.0');self.pkg=self.root/'patch.zip';self.zip(self.pkg,[R.EXE,'_internal/new.dll'])
    def sign(self,m):return R.canonical({'manifest':m,'signature':base64.b64encode(self.k.sign(R.canonical(m))).decode()})
    def manifest(self,p,v,base=None):return self.sign({'format':R.FORMAT,'repository':self.repo,'version':v,'base':base,'files':R.tree(p)})
    def zip(self,p,names):
        with zipfile.ZipFile(p,'w') as z:
            for n in names:z.write(self.new/n,n)
    def fetch(self,url,dest,limit):self.assertIn('afs-patch-0.40.0-to-0.41.0.zip',url);shutil.copyfile(self.pkg,dest)
    def prepare(self,check=lambda p,m:None):return R.prepare(self.root,self.raw,self.pub,self.repo,fetch=self.fetch,check=check)
    def test_delta_and_activate(self):
        v=self.prepare();self.assertEqual(R.state(self.root)['active'],'0.40.0');new=R.runtime(self.root,v);self.assertEqual(R.tree(new),R.tree(self.new));self.assertFalse((new/'_internal/obsolete.dll').exists());R.activate(self.root,v,self.pub,self.repo);self.assertEqual(R.state(self.root)['active'],v);self.assertEqual((self.root/'motores.json').read_text(),'keep');self.assertEqual(R.validate_runtime(self.old,self.pub,self.repo)['version'],'0.40.0')
    def test_rollback_and_replay(self):
        v=self.prepare();R.activate(self.root,v,self.pub,self.repo);R.rollback(self.root,self.pub,self.repo);self.assertEqual(R.state(self.root)['active'],'0.40.0');self.assertEqual(R.state(self.root)['highest'],'0.41.0');self.assertRaises(ValueError,self.prepare)
    def test_wrong_signature(self):
        obj=json.loads(self.raw);obj['manifest']['version']='9.0.0';self.assertRaises(InvalidSignature,R.verified,R.canonical(obj),self.pub,self.repo)
    def test_wrong_key(self):self.assertRaises(InvalidSignature,R.verified,self.raw,'00'*32,self.repo)
    def test_wrong_repo(self):self.assertRaises(ValueError,R.verified,self.raw,self.pub,'other/repo')
    def test_failed_check_preserves_original(self):
        def fail(*args):raise RuntimeError('smoke failed')
        self.assertRaises(RuntimeError,self.prepare,fail);self.assertEqual(R.state(self.root)['active'],'0.40.0');self.assertFalse(R.runtime(self.root,'0.41.0').exists())
    def test_bad_archive(self):
        with zipfile.ZipFile(self.pkg,'a') as z:z.writestr('../escape',b'x')
        self.assertRaises(ValueError,self.prepare);self.assertFalse((self.root/'escape').exists())
    def test_changed_archive(self):
        with zipfile.ZipFile(self.pkg,'w') as z:z.writestr(R.EXE,b'bad exe');z.write(self.new/'_internal/new.dll','_internal/new.dll')
        self.assertRaises(ValueError,self.prepare)
    def test_altered_base(self):
        (self.old/'_internal/same.dll').write_bytes(b'evil');self.assertRaises(ValueError,self.prepare)
    def test_extra_binary(self):
        (self.old/'_internal/extra.dll').write_bytes(b'x');self.assertRaises(ValueError,R.validate_runtime,self.old,self.pub,self.repo)
    def test_signed_bad_paths(self):
        for path in ('_internal/../escape','_internal/NUL.txt','_internal/COM1 .dll','_internal/a:stream','_internal/x.','_internal/a\\b','motores.json'):
            m=json.loads(self.raw)['manifest'];m['files'][path]={'size':1,'sha256':'a'*64};self.assertRaises(ValueError,R.verified,self.sign(m),self.pub,self.repo)
    def test_case_collision(self):
        m=json.loads(self.raw)['manifest'];m['files']['_internal/SAME.dll']=m['files']['_internal/same.dll'];self.assertRaises(ValueError,R.verified,self.sign(m),self.pub,self.repo)
    def test_full_fallback(self):
        m=json.loads(self.raw)['manifest'];m['base']=None;raw=self.sign(m);full=self.root/'full.zip';self.zip(full,R.tree(self.new))
        def fetch(url,dest,limit):self.assertIn('afs-full-0.41.0.zip',url);shutil.copyfile(full,dest)
        self.assertEqual(R.prepare(self.root,raw,self.pub,self.repo,fetch=fetch,check=lambda *a:None),'0.41.0')
    def test_urls(self):
        for url in ('http://github.com/a','https://github.com.evil.invalid/a','https://evil.invalid/a','https://user@github.com/a','https://github.com:444/a'):self.assertRaises(ValueError,R.url_check,url)
        self.assertEqual(R.url_check('https://release-assets.githubusercontent.com/a'),'https://release-assets.githubusercontent.com/a')
    def test_auto_setting(self):
        self.assertFalse(R.auto_enabled(self.root));R.set_auto(self.root,True);self.assertTrue(R.auto_enabled(self.root));R.set_auto(self.root,False);self.assertFalse(R.auto_enabled(self.root))

if __name__=='__main__':unittest.main()
