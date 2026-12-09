import unittest,tempfile,threading,json,sqlite3,zipfile,shutil,os
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import acquisition_resume as A, project_tools as T, projects as P, engine as E, setup_core

class ProjectAndAcquisition(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.src=self.root/'origin';self.src.mkdir();(self.src/'DCIM').mkdir();(self.src/'DCIM'/'a.jpg').write_bytes(b'abc');(self.src/'b.mp4').write_bytes(b'video');self.p=P.Project.create(self.root,'Caso');self.addCleanup(self.p.close)
    def start(self,profile='acquire'):
        return self.p.begin('usbresume',profile,str(self.src),{'kind':'folder'})
    def run_case(self,output,profile='acquire',**kw):
        return A.run(A.Folder(self.src),output,profile,authorized=True,log=lambda _:None,**kw)
    def state(self,case):return json.loads((case/'caso.json').read_text())['estado']
    def test_consent(self):
        with self.assertRaises(PermissionError):A.run(A.Folder(self.src),self.root/'out')
    def test_selective(self):
        rid,out=self.start('photos');case=self.run_case(out,'photos');self.p.finish(rid,case);self.assertEqual(self.state(case),'completo');self.assertEqual(len(self.p.list_items()),1);self.assertEqual(self.p.list_items()[0]['name'],'a.jpg');self.assertFalse(list((self.p.root/'Exportaciones').iterdir()))
    def test_resume_after_cancel(self):
        rid,out=self.start();cancel=threading.Event();case=self.run_case(out,cancel=cancel,progress=lambda n,t,b,tb:cancel.set() if n==1 else None);self.assertEqual(self.state(case),'cancelado');self.p.finish(rid,case);self.assertEqual(len(self.p.list_items()),1)
        self.p.close();self.p=P.Project(self.p.file);self.addCleanup(self.p.close);out=self.p.resume_acquisition(rid)
        calls=[];adapter=A.Folder(self.src);pull=adapter.pull
        def tracked(name,dst,cancel):calls.append(name);pull(name,dst,cancel)
        adapter.pull=tracked;case=A.run(adapter,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);self.assertEqual(self.state(case),'completo');self.assertEqual(len(calls),1);self.assertEqual(len(self.p.list_items()),2);self.assertEqual(self.p.export_acquisition(rid).joinpath('evidencia','b.mp4').read_bytes(),b'video')
    def test_changed_origin_not_replaced(self):
        rid,out=self.start();cancel=threading.Event();case=self.run_case(out,cancel=cancel,progress=lambda n,t,b,tb:cancel.set() if n==1 else None);self.p.finish(rid,case);(self.src/'DCIM'/'a.jpg').write_bytes(b'changed');self.p.resume_acquisition(rid);case=self.run_case(out);self.p.finish(rid,case);self.assertEqual(self.state(case),'parcial');self.assertEqual((case/'evidencia'/'DCIM'/'a.jpg').read_bytes(),b'abc')
    def test_wrong_source_or_profile(self):
        rid,out=self.start();self.run_case(out)
        with self.assertRaises(ValueError):self.run_case(out,'photos')
    def test_unregistered_destination_not_overwritten(self):
        rid,out=self.start();p=out/'adquisicion'/'evidencia'/'DCIM'/'a.jpg';p.parent.mkdir(parents=True);p.write_bytes(b'not ours');case=self.run_case(out);self.assertEqual(self.state(case),'parcial');self.assertEqual(p.read_bytes(),b'not ours')
    def test_invalid_paths(self):
        for name in ('../x','/sdcard/a','a/../b','a\\b','a/NUL.txt','a/C:foo','x.','a//b'):
            with self.assertRaises(ValueError):A.valid_rel(name)
    def test_space(self):
        rid,out=self.start();with_space=shutil._ntuple_diskusage(100,100,0)
        with patch('acquisition_resume.shutil.disk_usage',return_value=with_space):case=self.run_case(out)
        self.assertEqual(self.state(case),'parcial');self.assertIn('Espacio insuficiente',(case/'perfil.json').read_text())
    def test_source_unchanged_and_hash(self):
        before=E.sha256(self.src/'b.mp4');rid,out=self.start();case=self.run_case(out);self.assertEqual(E.sha256(self.src/'b.mp4'),before);self.assertEqual(E.sha256(case/'evidencia'/'b.mp4'),before)
    def test_recent(self):
        config=self.root/'recent.json';T.remember(self.p,config);T.remember(self.p,config);self.assertEqual(len(T.recent(config)),1);self.assertEqual(T.recent(config)[0]['name'],'Caso')
    def test_snapshot_retention(self):
        for _ in range(4):T.metadata_snapshot(self.p)
        self.assertEqual(len(list((self.p.work/'respaldo_catalogo').glob('*.sqlite'))),3)
    def test_backup_restore(self):
        rid,out=self.start();case=self.run_case(out);self.p.finish(rid,case);arc=T.backup(self.p,self.root/'case.afsbackup',log=lambda _:None);parent=self.root/'restored';parent.mkdir();q=P.Project(T.restore(arc,parent,log=lambda _:None));self.addCleanup(q.close);self.assertEqual(q.info['uuid'],self.p.info['uuid']);self.assertEqual(len(q.list_items()),2);self.assertEqual(q.path(q.list_items()[0]['id']).read_bytes(),self.p.path(self.p.list_items()[0]['id']).read_bytes())
    def test_backup_rejects_active(self):
        self.start()
        with self.assertRaises(ValueError):T.backup(self.p,self.root/'case.afsbackup')
    def test_bad_zip_path(self):
        arc=self.root/'evil.afsbackup'
        with zipfile.ZipFile(arc,'w') as z:
            z.writestr('../outside',b'bad');z.writestr(T.MANIFEST,json.dumps({'format':'AFS_BACKUP','version':1,'descriptor':'Caso.afsproj','project_uuid':'fake','files':[{'path':'../outside','bytes':3,'sha256':'x'}]}))
        with self.assertRaises(ValueError):T.restore(arc,self.root)
        self.assertFalse((self.root.parent/'outside').exists())
    def test_storage(self):self.assertGreater(T.storage(self.p)['bytes'],0)
    def test_package(self):
        for f in ('project_tools.py','project_manager_ui.py','acquisition_resume.py'):self.assertIn(f,setup_core.FILES)
    def test_adb_transport_changed(self):
        with patch('automatic.resolve_adb',return_value='adb'),patch('automatic.discover',return_value=[{'serial':'A','state':'device','transport_id':'2'}]):
            with self.assertRaises(ValueError):A.Android('adb',{'serial':'A','transport_id':'1'},True)
    def test_adb_unapproved(self):
        with self.assertRaises(PermissionError):A.Android('adb',{'serial':'A'})
    def test_adb_path_quoting_and_scope(self):
        with patch('automatic.resolve_adb',return_value='adb'),patch('automatic.discover',return_value=[{'serial':'A','state':'device','transport_id':'2'}]):
            a=A.Android('adb',{'serial':'A','transport_id':'2'},True);self.assertEqual(a.selector,['-t','2'])
            with patch.object(a,'shell',return_value=b'0'*64+b'  -\n') as m:
                self.assertEqual(a.digest("a' b.jpg",None),'0'*64);self.assertIn("'\"'\"'",m.call_args.args[0]);self.assertIn('/sdcard/',m.call_args.args[0])
    def test_cleanup_only_unverified_staging(self):
        rid,out=self.start();cancel=threading.Event();case=self.run_case(out,cancel=cancel,progress=lambda n,t,b,tb:cancel.set() if n==1 else None);self.p.finish(rid,case)
        with closing(sqlite3.connect(case/'progreso.sqlite')) as c:fid=c.execute("SELECT id FROM files WHERE state='pendiente'").fetchone()[0]
        stage=case/'temporal'/f'{fid}.part';stage.write_bytes(b'partial');verified=case/'evidencia'/'DCIM'/'a.jpg';self.assertTrue(verified.is_file());self.assertEqual(T.clean_staging(self.p)['files'],1);self.assertFalse(stage.exists());self.assertEqual(verified.read_bytes(),b'abc')
    def test_protected_android_scope(self):
        with patch('automatic.resolve_adb',return_value='adb'),patch('automatic.discover',return_value=[{'serial':'A','state':'device','transport_id':'2'}]):
            a=A.Android('adb',{'serial':'A','transport_id':'2'},True)
            for path in ('Android/data/com.app/file','Android/obb/foo'):
                with self.assertRaises(PermissionError):a.remote(path)
    def test_recover_prepared_checkpoint(self):
        rid,out=self.start();cancel=threading.Event();case=self.run_case(out,cancel=cancel,progress=lambda n,t,b,tb:cancel.set() if n==1 else None);self.p.finish(rid,case)
        with closing(sqlite3.connect(case/'progreso.sqlite')) as c:
            with c:c.execute("UPDATE files SET state='preparado' WHERE state='verificado'")
        self.p.resume_acquisition(rid);a=A.Folder(self.src);calls=[];orig=a.pull
        def tracked(name,dest,cancel):calls.append(name);orig(name,dest,cancel)
        a.pull=tracked;case=A.run(a,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);self.assertEqual(calls,['b.mp4']);self.assertEqual(self.state(case),'completo')
    def test_disconnect_preserves_files(self):
        rid,out=self.start();a=A.Folder(self.src);orig=a.pull
        def fail_second(name,dst,cancel):
            if name=='b.mp4':dst.write_bytes(b'vi');raise IOError('USB desconectado (simulado)')
            orig(name,dst,cancel)
        a.pull=fail_second;case=A.run(a,out,authorized=True,log=lambda _:None);self.p.finish(rid,case);self.assertEqual(self.state(case),'parcial');self.assertEqual(len(self.p.list_items()),1);self.assertEqual((case/'evidencia'/'DCIM'/'a.jpg').read_bytes(),b'abc');self.assertFalse((case/'evidencia'/'b.mp4').exists());self.p.resume_acquisition(rid);case=self.run_case(out);self.p.finish(rid,case);self.assertEqual(len(self.p.list_items()),2)
