import unittest,tempfile,json,sqlite3,threading,hashlib,importlib.util
from pathlib import Path
from unittest.mock import patch
import projects as P,project_tools as T,protected_backup as S,catalog_repair as R,acquisition_resume as A,engine as E,setup_core

class V32(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=P.Project.create(self.root,'Case');self.addCleanup(self.p.close);self.src=self.root/'source';self.src.mkdir();(self.src/'a.bin').write_bytes(b'0123456789')
    def interrupted(self):
        rid,out=self.p.begin('usbresume','acquire',str(self.src),{'kind':'folder'});a=A.Folder(self.src)
        def fail(name,dst,cancel):dst.write_bytes(b'0123');raise IOError('interrupted')
        a.pull=fail;case=A.run(a,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'parcial');return rid,out,case
    def test_resume_exact(self):
        rid,out,case=self.interrupted();self.p.resume_acquisition(rid);a=A.Folder(self.src);orig=a.pull_from;calls=[]
        def resume(name,dst,offset,size,cancel):calls.append(offset);orig(name,dst,offset,size,cancel)
        a.pull_from=resume;case=A.run(a,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);self.assertEqual(calls,[4]);self.assertEqual((case/'evidencia/a.bin').read_bytes(),b'0123456789');self.assertEqual(E.sha256(case/'evidencia/a.bin'),E.sha256(self.src/'a.bin'))
    def test_bad_prefix_restarts(self):
        rid,out,case=self.interrupted();(case/'temporal/1.part').write_bytes(b'xxxx');self.p.resume_acquisition(rid);a=A.Folder(self.src);orig=a.pull;calls=[]
        def pull(name,dst,cancel):calls.append(name);orig(name,dst,cancel)
        a.pull=pull;case=A.run(a,out,authorized=True,log=lambda _:None);self.assertEqual(calls,['a.bin']);self.assertEqual((case/'evidencia/a.bin').read_bytes(),b'0123456789')
    def test_catalog_repair(self):
        snap=T.metadata_snapshot(self.p);descriptor=self.p.file;db=self.p.db;self.p.close();db.write_bytes(b'broken');report=R.restore_snapshot(descriptor);r=json.loads(report.read_text());self.assertEqual(Path(r['original']).read_bytes(),b'broken');q=P.Project(descriptor);q.close();self.assertEqual(E.sha256(db),E.sha256(snap))
    def test_repair_healthy_rejected(self):
        T.metadata_snapshot(self.p);descriptor=self.p.file;self.p.close()
        with self.assertRaises(ValueError):R.restore_snapshot(descriptor)
    def test_repair_active_rejected(self):
        T.metadata_snapshot(self.p)
        with self.assertRaises(ValueError):R.restore_snapshot(self.p.file)
    def test_diagnostic(self):
        with patch('automatic.resolve_adb',return_value='adb'),patch('automatic.discover',return_value=[{'serial':'A','state':'device','transport_id':'2'}]):
            a=A.Android('adb',{'serial':'A','transport_id':'2'},True)
            with patch.object(a,'shell',return_value=b'fixture\n'):
                r=a.capabilities();self.assertTrue(r['reanudacion_por_bytes_posible']);self.assertTrue(r['almacenamiento_compartido_legible']);self.assertIn('ro.build.version.sdk',r['propiedades'])
    def test_package(self):
        self.assertIn('protected_backup.py',setup_core.FILES);self.assertIn('catalog_repair.py',setup_core.FILES)
    @unittest.skipUnless(importlib.util.find_spec('cryptography'),'Falta cryptography')
    def test_encrypted_backup_roundtrip(self):
        target=S.backup(self.p,self.root/'case.afssecure','password-very-long');self.assertEqual(target.read_bytes()[:8],S.MAGIC);parent=self.root/'restored';parent.mkdir();q=P.Project(S.restore(target,parent,'password-very-long'));self.addCleanup(q.close);self.assertEqual(q.info['uuid'],self.p.info['uuid'])
    @unittest.skipUnless(importlib.util.find_spec('cryptography'),'Falta cryptography')
    def test_wrong_password_no_output(self):
        src=self.root/'plain';src.write_bytes(b'secret');enc=S.encrypt(src,self.root/'encrypted','correct password');out=self.root/'out'
        with self.assertRaises(ValueError):S.decrypt(enc,out,'incorrect password')
        self.assertFalse(out.exists())
    @unittest.skipUnless(importlib.util.find_spec('cryptography'),'Falta cryptography')
    def test_tampered_no_output(self):
        src=self.root/'plain';src.write_bytes(b'secret');enc=S.encrypt(src,self.root/'encrypted','correct password');b=bytearray(enc.read_bytes());b[-17]^=1;enc.write_bytes(b);out=self.root/'out'
        with self.assertRaises(ValueError):S.decrypt(enc,out,'correct password')
        self.assertFalse(out.exists())

class RawCheckpoint(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=P.Project.create(self.root,'RawCase');self.addCleanup(self.p.close)
    def test_raw_resume_no_duplicates(self):
        import raw_resume as R
        a=b'\xff\xd8\xffhello\xff\xd9';b=b'\xff\xd8\xffworld\xff\xd9';src=self.root/'raw';src.write_bytes(a+b'\x00'*100+b)
        rid,out=self.p.begin('raw',None,str(src),{});cancel=threading.Event()
        with patch.object(R,'WINDOW',32):
            case=R.run(src,out,authorized=True,cancel=cancel,log=lambda _:None,progress=lambda p,t:cancel.set() if p>=32 else None)
            self.p.finish(rid,case);self.assertEqual(len(self.p.list_items()),1);self.assertFalse(self.p.list_items()[0]['exportable']);old=json.loads((case/'caso.json').read_text());self.assertEqual(old['bytes_escaneados'],32)
            self.p.resume_scan(rid);case=R.run(src,out,authorized=True,log=lambda _:None);self.p.finish(rid,case)
        self.assertEqual(len(self.p.list_items()),2);self.assertTrue(all(i['exportable'] for i in self.p.list_items()));self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'completo')
    def test_changed_image_blocks_export(self):
        import raw_resume as R
        src=self.root/'raw';src.write_bytes(b'\xff\xd8\xffhello\xff\xd9'+b'\x00'*100);rid,out=self.p.begin('raw',None,str(src),{});cancel=threading.Event()
        with patch.object(R,'WINDOW',32):case=R.run(src,out,authorized=True,cancel=cancel,log=lambda _:None,progress=lambda p,t:cancel.set() if p>=32 else None)
        self.p.finish(rid,case);src.write_bytes(src.read_bytes()[:-1]+b'x');self.p.resume_scan(rid);case=R.run(src,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'origen_modificado');self.assertFalse(self.p.list_items()[0]['exportable'])
    def test_split_signature_crosses_part_and_window(self):
        import raw_resume as R
        from images import SplitImage
        src=b'\x00'*31+b'\xff\xd8\xffhello\xff\xd9';a=self.root/'a';b=self.root/'b';a.write_bytes(src[:32]);b.write_bytes(src[32:]);rid,out=self.p.begin('split',None,'parts',{})
        with patch.object(R,'WINDOW',32):case=R.run(SplitImage([a,b]),out,authorized=True,log=lambda _:None)
        self.p.finish(rid,case);self.assertEqual(len(self.p.list_items()),1);self.assertEqual(self.p.path(self.p.list_items()[0]['id']).read_bytes(),src[31:])
