import csv, json, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import engine as E, ewf_resume as W, inventory_resume as I, projects as P, setup_core
from test_v06 import Backend
from test_v15 import fixture as ext_fixture
from test_v17 import fixture as f2_fixture

class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.out=self.root/'out';self.src=self.root/'case.E01';self.src.write_bytes(b'synthetic container');self.data=b'abcdefgh'*32
    def read(self,case):return json.loads((case/'caso.json').read_text())
    def ewf(self,**kw):return W.run(self.src,self.out,authorized=True,backend=Backend([self.src],self.data),log=lambda _:None,**kw)
    def interrupted(self):
        stop=threading.Event()
        with patch.object(W,'CHUNK',32):case=self.ewf(cancel=stop,progress=lambda n,t:stop.set() if n>=64 else None)
        self.assertEqual(self.read(case)['estado'],'cancelado');self.assertEqual((case/'imagen.raw.part').read_bytes(),self.data[:64]);self.assertFalse((case/'imagen.raw').exists());return case
    def test_ewf_resume_exact(self):
        case=self.interrupted();self.assertEqual(self.ewf(),case);self.assertEqual((case/'imagen.raw').read_bytes(),self.data);self.assertEqual(self.read(case)['bytes_reutilizados'],64);self.assertEqual(self.read(case)['sha256_salida'],E.sha256(case/'imagen.raw'));self.assertFalse((case/'imagen.raw.part').exists())
    def test_ewf_modified_prefix(self):
        case=self.interrupted();(case/'imagen.raw.part').write_bytes(b'X'*64);self.ewf();self.assertEqual(self.read(case)['estado'],'error');self.assertFalse((case/'imagen.raw').exists());self.assertEqual((case/'imagen.raw.part').read_bytes(),b'X'*64)
    def test_ewf_modified_source(self):
        case=self.interrupted();self.src.write_bytes(b'changed');self.ewf();self.assertEqual(self.read(case)['estado'],'error');self.assertFalse((case/'imagen.raw').exists())
    def test_ewf_missing_segment(self):
        (self.root/'case.E02').write_bytes(b'extra');self.assertRaises(ValueError,self.ewf)
    def test_ewf_repeat_completed(self):
        case=self.ewf();self.ewf();self.assertEqual(self.read(case)['estado'],'completo');self.assertEqual(self.read(case)['bytes_reutilizados'],len(self.data))
    def test_authorization(self):
        self.assertRaises(PermissionError,W.run,self.src,self.out,backend=Backend([self.src],self.data));self.assertRaises(PermissionError,I.run,self.src,self.out,'extscan',0,1,16)
    def test_ext_resume(self):
        p=self.root/'ext.raw';p.write_bytes(ext_fixture(free=True)[0]);stop=threading.Event();h=E.sha256(p)
        with patch.object(I,'BATCH',4):
            case=I.run(p,self.out,'extscan',0,1,16,lambda _:None,stop,authorized=True,progress=lambda n,t:stop.set() if n>=12 else None)
            self.assertEqual(self.read(case)['estado'],'cancelado');self.assertEqual(self.read(case)['siguiente'],13);self.assertFalse((case/'candidatos_ext4.csv').exists())
            case=I.run(p,self.out,'extscan',0,1,16,lambda _:None,authorized=True)
        self.assertEqual(self.read(case)['estado'],'completo');self.assertEqual(E.sha256(p),h)
        with (case/'candidatos_ext4.csv').open(encoding='utf-8-sig') as f:self.assertEqual([r['inodo'] for r in csv.DictReader(f)],['12'])
    def test_f2_resume(self):
        p=self.root/'f2.raw';p.write_bytes(f2_fixture());stop=threading.Event()
        with patch.object(I,'BATCH',2):
            case=I.run(p,self.out,'f2fsscan',0,1022,4,lambda _:None,stop,authorized=True,progress=lambda n,t:stop.set())
            self.assertEqual(self.read(case)['estado'],'cancelado');self.assertEqual(self.read(case)['siguiente'],1024)
            case=I.run(p,self.out,'f2fsscan',0,1022,4,lambda _:None,authorized=True)
        with (case/'tablas_f2fs.csv').open(encoding='utf-8-sig') as f:self.assertEqual([r['tabla'] for r in csv.DictReader(f)],['NAT','NAT','SIT','SIT'])
    def test_inventory_changed_source(self):
        p=self.root/'ext.raw';p.write_bytes(ext_fixture(free=True)[0]);case=I.run(p,self.out,'extscan',0,1,16,lambda _:None,authorized=True);p.write_bytes(p.read_bytes()+b'X');I.run(p,self.out,'extscan',0,1,16,lambda _:None,authorized=True);self.assertEqual(self.read(case)['estado'],'error')
    def test_project_ewf_resume(self):
        p=P.Project.create(self.root,'Project');self.addCleanup(p.close);rid,out=p.begin('ewf',None,str(self.src),{});stop=threading.Event()
        with patch.object(W,'CHUNK',32):
            case=W.run(self.src,out,lambda _:None,stop,authorized=True,backend=Backend([self.src],self.data),progress=lambda n,t:stop.set() if n>=64 else None);p.finish(rid,case)
        self.assertFalse(p.list_items());self.assertEqual(p.resume_scan(rid),out);case=W.run(self.src,out,lambda _:None,authorized=True,backend=Backend([self.src],self.data));p.finish(rid,case);self.assertEqual(len(p.list_items()),1);self.assertTrue(p.list_items()[0]['exportable'])
    def test_installer(self):self.assertIn('ewf_resume.py',setup_core.FILES);self.assertIn('inventory_resume.py',setup_core.FILES)

class SQLiteResume(unittest.TestCase):
    def setUp(self):
        import sqlite3
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.src=self.root/'test.db';self.out=self.root/'out'
        with sqlite3.connect(self.src) as c:c.execute('CREATE TABLE example(n)');c.executemany('INSERT INTO example VALUES(?)',[(i,) for i in range(100)])
        c.close();self.h=E.sha256(self.src)
    def call(self,**kw):
        import sqlite_resume as S
        with patch('sqlite_resume.D.locate',return_value=''):return S.run(self.src,self.out,authorized=True,log=lambda _:None,**kw)
    def report(self,c):return json.loads((c/'caso.json').read_text())
    def test_resume_stages(self):
        import sqlite3
        stop=threading.Event();case=self.call(cancel=stop,progress=lambda n,t:stop.set() if n==1 else None);self.assertEqual(self.report(case)['estado'],'cancelado');self.assertTrue((case/'analisis'/'etapa.json').exists());self.assertFalse((case/'backup').exists());case=self.call();self.assertEqual(self.report(case)['estado'],'parcial');self.assertEqual(self.report(case)['etapas_reutilizadas'],['analisis']);self.assertEqual(self.h,E.sha256(self.src))
        with sqlite3.connect(case/'backup'/'base_validada.db') as c:self.assertEqual(c.execute('SELECT count(*) FROM example').fetchone()[0],100)
        c.close()
    def test_modified_stage(self):
        case=self.call();(case/'backup'/'base_validada.db').write_bytes(b'damaged');case=self.call();self.assertEqual(self.report(case)['estado'],'error')
    def test_changed_source(self):
        case=self.call();self.src.write_bytes(b'changed');case=self.call();self.assertEqual(self.report(case)['estado'],'error')
    def test_resume_project_partial(self):
        import sqlite_resume as S
        p=P.Project.create(self.root,'Case');self.addCleanup(p.close);rid,out=p.begin('sqlitelab',None,str(self.src),{})
        with patch('sqlite_resume.D.locate',return_value=''):
            case=S.run(self.src,out,authorized=True,log=lambda _:None);p.finish(rid,case);self.assertEqual(p.resume_scan(rid),out);self.assertEqual(len(p.list_items()),1);case=S.run(self.src,out,authorized=True,log=lambda _:None);p.finish(rid,case)
        self.assertEqual(len(p.list_items()),1);self.assertTrue(p.list_items()[0]['exportable'])
