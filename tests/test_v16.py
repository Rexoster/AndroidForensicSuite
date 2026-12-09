import csv, io, json, struct, tempfile, threading, unittest
from pathlib import Path
import engine as E, ext_scan as S, ext_recovery as R, setup_core
from test_v15 import fixture

class ScanTest(unittest.TestCase):
    def scan(self,b,**kw):
        rows=[]; result=S.scan_volume(R.ExtVolume(io.BytesIO(b),0,len(b)),rows.append,**kw); return result,rows
    def test_free_candidate(self):
        b,_,_=fixture(free=True); r,rows=self.scan(b); self.assertEqual(r['examinados'],16); self.assertEqual(r['coherentes'],1); self.assertEqual(rows[0]['inodo'],12); self.assertEqual(rows[0]['estado'],'candidato_no_confirmado')
    def test_active_excluded(self):
        b,_,_=fixture(); r,rows=self.scan(b); self.assertEqual(r['asignados'],1); self.assertFalse(rows)
    def test_reused_rejected(self):
        b,_,_=fixture(free=True); b[3072+19//8]|=1<<(19%8); r,rows=self.scan(b); self.assertEqual(r['rechazados'],1); self.assertIn('reutilización',rows[0]['motivo'])
    def test_range_resume(self):
        b,_,_=fixture(free=True); a,_=self.scan(b,limit=11); r,rows=self.scan(b,start=a['siguiente_inodo']); self.assertEqual(a['limite_alcanzado'],'inodos'); self.assertEqual(rows[0]['inodo'],12); self.assertEqual(r['examinados'],5)
    def test_candidate_limit(self):
        b,_,_=fixture(free=True); r,_=self.scan(b,max_candidates=1); self.assertEqual(r['siguiente_inodo'],13); self.assertEqual(r['limite_alcanzado'],'candidatos')
    def test_uninitialized_skipped(self):
        b,_,_=fixture(free=True); struct.pack_into('<H',b,2048+18,1); r,rows=self.scan(b); self.assertEqual(r['omitidos'],16); self.assertFalse(rows)
    def test_cancel(self):
        b,_,_=fixture(); event=threading.Event(); event.set()
        with self.assertRaises(E.Cancelled):S.scan_volume(R.ExtVolume(io.BytesIO(b),0,len(b),event),lambda r:None)
    def test_invalid_range(self):
        b,_,_=fixture();
        with self.assertRaises(ValueError):self.scan(b,start=0)
    def test_report_integrity(self):
        b,_,_=fixture(free=True)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'disk.raw';p.write_bytes(b);h=E.sha256(p);case=S.scan(p,Path(d)/'out');r=json.loads((case/'inventario_ext4.json').read_text()); self.assertEqual(r['estado'],'completo'); self.assertEqual(h,E.sha256(p)); self.assertEqual(r['sha256_csv'],E.sha256(case/'candidatos_ext4.csv')); self.assertFalse(list(case.glob('*.bin')))
            with (case/'candidatos_ext4.csv').open(encoding='utf-8-sig') as f:self.assertEqual(list(csv.DictReader(f))[0]['inodo'],'12')
    def test_partial_report(self):
        b,_,_=fixture(free=True)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'disk.raw';p.write_bytes(b);case=S.scan(p,Path(d)/'out',limit=4);r=json.loads((case/'inventario_ext4.json').read_text()); self.assertEqual(r['estado'],'parcial');self.assertEqual(r['siguiente_inodo'],5)
    def test_install(self):self.assertIn('ext_scan.py',setup_core.FILES)
