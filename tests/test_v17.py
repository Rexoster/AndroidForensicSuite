import csv, io, json, tempfile, threading, unittest
from pathlib import Path
import engine as E, f2fs_inventory as F, setup_core


def put(b,off,v,size=4): b[off:off+size]=v.to_bytes(size,'little')


def fixture():
    # Synthetic 4 KiB blocks, two checkpoint/SIT/NAT segments, one SSA and two main.
    blocks=5120; raw=bytearray(blocks*4096); sb=bytearray(124)
    for off,val in [(0,0xf2f52010),(8,9),(12,3),(16,12),(20,9),(36,blocks),(48,9),(52,2),(56,2),(60,2),(64,1),(68,2),(72,512),(76,512),(80,1536),(84,2560),(88,3584),(92,4096)]: put(sb,off,val,8 if off==36 else 4)
    raw[1024:1148]=sb; raw[5120:5244]=sb
    p=2560*4096; put(raw,p+1,9);put(raw,p+5,4097); put(raw,p+10,8);put(raw,p+14,1)
    p=1536*4096; put(raw,p,2,2);raw[p+2]=3;put(raw,p+74,4,2);raw[p+76]=1
    return raw

class F2FSInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.raw=fixture()
    def test_nat(self):
        rows=[]; r=F.inspect(io.BytesIO(self.raw),0,len(self.raw),rows.append,limit=1)
        self.assertEqual(rows[0]['coherentes'],1);self.assertEqual(rows[0]['inconsistentes'],1);self.assertEqual(rows[0]['vacias'],453);self.assertEqual(r['siguiente_bloque'],1);self.assertFalse(r['checkpoint_validado'])
    def test_sit(self):
        rows=[];F.inspect(io.BytesIO(self.raw),0,len(self.raw),rows.append,start=1024,limit=1)
        self.assertEqual(rows[0]['tabla'],'SIT'); self.assertEqual(rows[0]['coherentes'],1);self.assertEqual(rows[0]['inconsistentes'],1);self.assertEqual(rows[0]['bits_validos'],3)
    def test_both_tables(self):
        rows=[];r=F.inspect(io.BytesIO(self.raw),0,len(self.raw),rows.append,start=1023,limit=2); self.assertEqual([x['tabla'] for x in rows],['NAT','SIT']); self.assertFalse(r['completo'])
    def test_complete(self):
        r=F.inspect(io.BytesIO(self.raw),0,len(self.raw),lambda _:None); self.assertTrue(r['completo']);self.assertEqual(r['bloques_totales'],2048)
    def test_bad_copy(self):
        b=bytearray(self.raw); b[5120]=0
        with self.assertRaisesRegex(ValueError,'coincidentes'): F.inspect(io.BytesIO(b),0,len(b),lambda _:None)
    def test_short(self):
        with self.assertRaisesRegex(ValueError,'truncada'): F.inspect(io.BytesIO(self.raw[:8192]),0,8192,lambda _:None)
    def test_bad_range(self):
        for kw in ({'start':2048},{'limit':4097},{'start':-1}):
            with self.assertRaises(ValueError):F.inspect(io.BytesIO(self.raw),0,len(self.raw),lambda _:None,**kw)
    def test_reserved(self):
        b=bytearray(4096);put(b,5,0xffffffff); self.assertEqual(F.summarize_nat(b,10,20)['reservadas'],1)
    def test_cancel(self):
        c=threading.Event();c.set()
        with self.assertRaises(E.Cancelled):F.inspect(io.BytesIO(self.raw),0,len(self.raw),lambda _:None,cancel=c)
    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'disk.raw';p.write_bytes(self.raw);h=E.sha256(p);case=F.run(p,Path(d)/'out',limit=2);r=json.loads((case/'diagnostico_f2fs.json').read_text());self.assertEqual(r['estado'],'parcial',r);self.assertEqual(h,E.sha256(p));self.assertEqual(r['sha256_csv'],E.sha256(case/'tablas_f2fs.csv'));self.assertFalse(list(case.glob('*.bin')))
    def test_installer(self):self.assertIn('f2fs_inventory.py',setup_core.FILES)
