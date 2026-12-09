import hashlib, json, sqlite3, struct, tempfile, threading, unittest, zipfile, zlib, io, csv
from pathlib import Path
import engine

SILENT=lambda x:None

def png():
    def chunk(k,d): return struct.pack('>I',len(d))+k+d+struct.pack('>I',zlib.crc32(k+d))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00\xff\x00\x00'))+chunk(b'IEND',b'')

def zipped():
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w') as z: z.writestr('sample.txt','synthetic test')
    return f.getvalue()

class Tests(unittest.TestCase):
    def setUp(self): self.t=tempfile.TemporaryDirectory(); self.p=Path(self.t.name); self.o=self.p/'out'
    def tearDown(self): self.t.cleanup()
    def test_carve_all_and_hash(self):
        src=self.p/'disk.raw'; parts=[b'\xff\xd8\xffsynthetic\xff\xd9',png(),b'%PDF-1.4\nsynthetic\n%%EOF',zipped()]; src.write_bytes(b'noise'.join(parts)); original=src.read_bytes()
        case=engine.carve_image(src,self.o,log=SILENT); actual={p.suffix:p.read_bytes() for p in (case/'recuperados').iterdir()}; self.assertEqual(actual,{'.jpg':parts[0],'.png':parts[1],'.pdf':parts[2],'.zip':parts[3]}); self.assertEqual(src.read_bytes(),original); info=json.loads((case/'caso.json').read_text()); self.assertEqual(info['sha256_inicial'],hashlib.sha256(original).hexdigest()); self.assertTrue(info['origen_sin_cambios'])
    def test_cross_chunk(self):
        src=self.p/'cross.raw'; src.write_bytes(b'x'*(4*engine.MIB-3)+png()); case=engine.carve_image(src,self.o,log=SILENT); self.assertEqual(len(list((case/'recuperados').iterdir())),1)
    def test_reject_bad_png_and_truncated_jpg(self):
        src=self.p/'bad.raw'; b=bytearray(png()); b[-1]^=1; src.write_bytes(b+b'\xff\xd8\xffunfinished'); case=engine.carve_image(src,self.o,log=SILENT); self.assertEqual(len(list((case/'recuperados').iterdir())),0)
    def test_limit(self):
        src=self.p/'limit.raw'; src.write_bytes(png()+png()); case=engine.carve_image(src,self.o,max_candidates=1,log=SILENT); self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'parcial_limite')
    def test_cancel(self):
        src=self.p/'cancel.raw'; src.write_bytes(png()); event=threading.Event(); event.set(); case=engine.carve_image(src,self.o,log=SILENT,cancel=event); self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'cancelado')
    def test_inventory_and_sqlite(self):
        source=self.p/'input'; source.mkdir(); db=source/'test.db'; con=sqlite3.connect(db); con.execute('create table messages(msg text, payload blob)'); con.execute('insert into messages values (?,?)',('synthetic message',b'abc')); con.commit(); con.close(); before=engine.sha256(db); case=engine.inventory(source,self.o,log=SILENT); result=json.loads((case/'sqlite/db_00001/sqlite.json').read_text()); self.assertEqual(result['tablas'][0]['filas_exportadas'],1); self.assertEqual(engine.sha256(db),before); self.assertIn('synthetic message',(case/'sqlite/db_00001/tabla_0000.jsonl').read_text())
    def test_freelist_residue(self):
        source=self.p/'input'; source.mkdir(); db=source/'residue.db'; con=sqlite3.connect(db); con.execute('pragma secure_delete=off'); con.execute('pragma page_size=1024'); con.execute('create table olddata(t text)'); con.executemany('insert into olddata values (?)',[('SYNTHETIC_RESIDUAL_TEXT_'+str(i)+'X'*700,) for i in range(50)]); con.commit(); con.execute('drop table olddata'); con.commit(); con.close(); case=engine.inventory(source,self.o,log=SILENT); report=json.loads((case/'sqlite/db_00001/sqlite.json').read_text()); self.assertGreater(report['residuos']['fragmentos'],0); self.assertIn('SYNTHETIC_RESIDUAL_TEXT',(case/'sqlite/db_00001/fragmentos.csv').read_text())
    def test_wal_residue(self):
        source=self.p/'input'; source.mkdir(); db=source/'wal.db'; con=sqlite3.connect(db); con.execute('pragma journal_mode=wal'); con.execute('pragma wal_autocheckpoint=0'); con.execute('create table messages(t text)'); con.execute('insert into messages values (?)',('SYNTHETIC_WAL_MESSAGE',)); con.commit(); wal=Path(str(db)+'-wal'); h=engine.sha256(wal); dest=self.p/'analysis'; report=engine.analyze_sqlite(db,dest); self.assertIn('SYNTHETIC_WAL_MESSAGE',(dest/'fragmentos.csv').read_text()); self.assertEqual(report['tablas'][0]['filas_exportadas'],1); self.assertEqual(engine.sha256(wal),h); con.close()
    def test_separate(self):
        source=self.p/'input'; source.mkdir(); self.assertRaises(ValueError,engine.inventory,source,source/'out')
    def test_adb_invalid_serial(self): self.assertRaises(ValueError,engine.adb_copy,'adb','-bad',self.o)
if __name__=='__main__': unittest.main()
