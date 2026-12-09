import tempfile,unittest,threading,json,sqlite3
from pathlib import Path
from unittest.mock import patch
import projects as P,raw_resume as R,catalog_repair as C,windows_checks as W,usb_validation as U,acquisition_resume as A,setup_core

class ProjectRecovery(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=P.Project.create(self.root,'Case');self.addCleanup(self.p.close)
    def make(self):
        source=self.root/'source.raw';source.write_bytes(b'\xff\xd8\xffhello\xff\xd9');rid,out=self.p.begin('raw',None,str(source),{});case=R.run(source,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);return case
    def test_rebuild_no_backup(self):
        self.make();db=self.p.db;file=self.p.file;self.p.close();db.write_bytes(b'damaged')
        report=C.rebuild_from_manifests(file);r=json.loads(report.read_text());self.assertEqual(r['candidatos_verificados'],1);self.assertEqual((report.parent/'catalogo_original.sqlite').read_bytes(),b'damaged')
        q=P.Project(file);self.addCleanup(q.close);self.assertEqual(len(q.list_items()),1);self.assertFalse(q.list_items()[0]['exportable']);self.assertEqual(q.runs()[0]['mode'],'reindexado')
    def test_rebuild_reject_tamper(self):
        case=self.make();next((case/'recuperados').iterdir()).write_bytes(b'bad');self.p.close();self.p.db.write_bytes(b'broken');r=json.loads(C.rebuild_from_manifests(self.p.file).read_text());self.assertEqual(r['candidatos_verificados'],0);self.assertEqual(len(r['omitidos']),1)
    def test_rebuild_refuses_healthy(self):
        self.make();self.p.close()
        with self.assertRaises(ValueError):C.rebuild_from_manifests(self.p.file)
    def test_rebuild_no_reports_preserves_original(self):
        self.p.close();self.p.db.write_bytes(b'broken')
        with self.assertRaises(ValueError):C.rebuild_from_manifests(self.p.file)
        self.assertEqual(self.p.db.read_bytes(),b'broken')
    def test_rebuild_cancellation(self):
        self.make();self.p.close();self.p.db.write_bytes(b'broken');stop=threading.Event();stop.set()
        import engine as E
        with self.assertRaises(E.Cancelled):C.rebuild_from_manifests(self.p.file,stop)
        self.assertEqual(self.p.db.read_bytes(),b'broken')
    def test_filtered_profile_resumes(self):
        source=self.root/'source.raw';jpg=b'\xff\xd8\xffhello\xff\xd9';pdf=b'%PDF-1.4\nhello\n%%EOF';source.write_bytes(jpg+b'\0'*100+pdf+b'\0'*100+jpg);rid,out=self.p.begin('profiles','photos',str(source),{'kind':'raw'});cancel=threading.Event()
        with patch.object(R,'WINDOW',32):
            case=R.run(source,out,authorized=True,kinds={'jpg'},log=lambda _:None,cancel=cancel,progress=lambda p,t:cancel.set() if p>=32 else None);self.p.finish(rid,case);self.assertEqual(len(self.p.list_items()),1);self.assertFalse(self.p.list_items()[0]['exportable']);self.p.resume_scan(rid)
            case=R.run(source,out,authorized=True,kinds={'jpg'},log=lambda _:None);self.p.finish(rid,case)
        self.assertEqual(len(self.p.list_items()),2);self.assertTrue(all(i['category']=='imagen' and i['exportable'] for i in self.p.list_items()))
    def test_changed_filter_rejected(self):
        source=self.root/'source.raw';source.write_bytes(b'\xff\xd8\xffhello\xff\xd9');rid,out=self.p.begin('profiles','photos',str(source),{});R.run(source,out,authorized=True,kinds={'jpg'},log=lambda _:None)
        case=R.run(source,out,authorized=True,kinds={'pdf'},log=lambda _:None);self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'error')

class HostChecks(unittest.TestCase):
    def test_assoc_exact(self):self.assertEqual(W.association_report(r'"C:\AFS\AndroidForensicSuite.exe" "%1"',r'c:\afs\AndroidForensicSuite.exe')['estado'],'coincide')
    def test_assoc_unexpected_args(self):self.assertEqual(W.association_report(r'"C:\AFS\AndroidForensicSuite.exe" "%1" extra',r'C:\AFS\AndroidForensicSuite.exe')['estado'],'no_coincide')
    def test_wpd_presence_not_access(self):
        with patch.object(W,'powershell_json',return_value=[{'FriendlyName':'Test'}]):self.assertIn('No demuestra',W.portable_devices()['alcance'])
    def test_usb_fixture_local(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/U.NAME;p.parent.mkdir();p.write_bytes(U.DATA);r=U.run(A.Folder(root));self.assertEqual(r['estado'],'correcto');self.assertEqual(p.read_bytes(),U.DATA)
    def test_usb_wrong_fixture_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/U.NAME;p.parent.mkdir();p.write_bytes(b'wrong')
            with self.assertRaises(ValueError):U.run(A.Folder(root))
    def test_package(self):self.assertIn('windows_checks.py',setup_core.FILES);self.assertIn('usb_validation.py',setup_core.FILES)
