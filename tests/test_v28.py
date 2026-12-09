from contextlib import closing
import json, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import engine as E, ext_scan as S, ewf, sqlite_lab as L, install_all as I
from test_v15 import fixture
from test_v06 import Backend

class V28(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.root=Path(self.t.name)
    def batch(self,free=True,**kw):
        image=self.root/'lab.img'; image.write_bytes(fixture(free=free)[0]); before=E.sha256(image)
        case=S.recover_batch(image,self.root/'out',log=lambda _:None,**kw)
        self.assertEqual(E.sha256(image),before)
        return case,json.loads((case/'recuperacion_ext4_lote.json').read_text())
    def test_batch_export(self):
        case,r=self.batch();self.assertEqual(r['estado'],'completo'); self.assertEqual(len(r['exportados']),1)
        f=case/r['exportados'][0]['archivo'];self.assertEqual(f.read_bytes(),b'A'*1024+b'\0'*1024+b'B'*452);self.assertEqual(E.sha256(f),r['exportados'][0]['sha256'])
    def test_batch_no_active_file(self):
        _,r=self.batch(free=False);self.assertFalse(r['exportados'])
    def test_batch_output_limit(self):
        case,r=self.batch(max_total_bytes=100);self.assertEqual(r['estado'],'parcial');self.assertFalse(list(case.rglob('*.bin')));self.assertIn('Límite',r['no_exportados'][0]['motivo'])
    def test_batch_resume(self):
        _,r=self.batch(limit=11);self.assertEqual(r['estado'],'parcial');self.assertEqual(r['inventario']['siguiente_inodo'],12)
    def test_batch_reused_blocks(self):
        b,_,_=fixture(free=True);b[3072+19//8]|=1<<(19%8);image=self.root/'lab.img';image.write_bytes(b)
        case=S.recover_batch(image,self.root/'out',log=lambda _:None);r=json.loads((case/'recuperacion_ext4_lote.json').read_text());self.assertEqual(r['estado'],'parcial');self.assertFalse(list(case.rglob('*.bin')));self.assertIn('reutilización',r['no_exportados'][0]['motivo'])
    def test_batch_invalidated_source(self):
        image=self.root/'lab.img';image.write_bytes(fixture(free=True)[0]);old=S.scan_volume
        def changed(*a,**k):
            result=old(*a,**k);image.write_bytes(image.read_bytes()+b'x');return result
        with patch('ext_scan.scan_volume',side_effect=changed):case=S.recover_batch(image,self.root/'out',log=lambda _:None)
        r=json.loads((case/'recuperacion_ext4_lote.json').read_text());self.assertEqual(r['estado'],'error');self.assertFalse(list(case.rglob('*.bin')))
    def test_ewf_hidden_segment(self):
        a=self.root/'lab.E01';a.write_bytes(b'first');(self.root/'lab.E02').write_bytes(b'extra')
        with self.assertRaisesRegex(RuntimeError,'segmentos omitidos'):ewf.verify(a,self.root/'out',backend=Backend([a],b'synthetic'))
    def test_ewf_new_segment(self):
        a=self.root/'lab.E01';a.write_bytes(b'first');b=Backend([a],b'synthetic');old=b.close
        def close():old();(self.root/'lab.E02').write_bytes(b'new')
        b.close=close
        with self.assertRaisesRegex(RuntimeError,'añadidos'):ewf.export(a,self.root/'out',backend=b)
        self.assertFalse(list((self.root/'out').rglob('*.raw*')))
    def test_ewf_unrelated_series(self):
        a=self.root/'lab.E01';a.write_bytes(b'first');(self.root/'other.E02').write_bytes(b'unrelated')
        case=ewf.verify(a,self.root/'out',backend=Backend([a],b'synthetic'));self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'completo_sin_digest_interno')
    def test_sqlite_two_outputs(self):
        import sqlite3
        p=self.root/'sample.db'
        with closing(sqlite3.connect(p)) as con, con:con.execute('create table t(v)');con.execute('insert into t values(1)')
        h=E.sha256(p);commands=[]
        class Fake:
            returncode=0
            def __init__(self,args,**kw):commands.append(args[-1]);kw['stdout'].write(('SQL example '+args[-1]).encode())
            def poll(self):return 0
        with patch('dependencies.locate',return_value='sqlite3'),patch('sqlite_lab.subprocess.Popen',Fake):case=L.run(p,self.root/'out',log=lambda _:None)
        r=json.loads((case/'laboratorio_sqlite.json').read_text());self.assertEqual(commands,['.recover','.recover --ignore-freelist']);self.assertFalse(r['comparacion_recover']['salidas_identicas']);self.assertTrue((case/'recuperacion_sin_freelist.sql').is_file());self.assertEqual(E.sha256(p),h)
    def test_install_marks_recover_failure(self):
        exe=self.root/'sqlite3';exe.write_bytes(b'dummy');status={'sqlitecli':{'ruta':str(exe),'estado':'verificado'}}
        with patch('dependency_health.scan',side_effect=[{'sqlitecli':dict(status['sqlitecli'])},status]),patch('fixture_checks.sqlite_recover_test',side_effect=ValueError('prueba fallida')),patch('setup_core.refresh_path'):
            _,r=I.execute([],{},self.root,log=lambda _:None)
        self.assertEqual(r['autoprueba_sqlite_recover']['estado'],'error');self.assertEqual(r['despues']['sqlitecli']['estado'],'error');self.assertIn('sqlitecli',r['requieren_revision'])
    def test_install_marks_recover_success(self):
        exe=self.root/'sqlite3';exe.write_bytes(b'dummy');status={'sqlitecli':{'ruta':str(exe),'estado':'verificado'}}
        with patch('dependency_health.scan',return_value=status),patch('fixture_checks.sqlite_recover_test',return_value='100/100') as probe,patch('setup_core.refresh_path'):
            _,r=I.execute([],{},self.root,log=lambda _:None)
        probe.assert_called_once();self.assertEqual(r['autoprueba_sqlite_recover']['estado'],'correcto')
