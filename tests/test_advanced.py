import csv, io, json, os, sqlite3, struct, tempfile, threading, unittest, wave, sys
from pathlib import Path
from unittest.mock import patch
import engine as E, advanced as A, formats

silent=lambda s:None

def box(k, data): return struct.pack('>I4s',len(data)+8,k)+data

def riff(form,chunks):
    payload=form+b''.join(k+struct.pack('<I',len(v))+v+(b'\0' if len(v)%2 else b'') for k,v in chunks)
    return b'RIFF'+struct.pack('<I',len(payload))+payload

class AdvancedTests(unittest.TestCase):
    def setUp(self): self.temp=tempfile.TemporaryDirectory(); self.p=Path(self.temp.name); self.out=self.p/'out'
    def tearDown(self): self.temp.cleanup()
    def read(self,p): return json.loads(p.read_text(encoding='utf-8'))
    def carve(self, data):
        p=self.p/'sample.raw'; p.write_bytes(data); c=E.carve_image(p,self.out,log=silent); self.assertEqual(p.read_bytes(),data); return list((c/'recuperados').iterdir())
    def test_wav_webp_avi(self):
        b=io.BytesIO()
        with wave.open(b,'wb') as w: w.setparams((1,2,8000,0,'NONE','not compressed')); w.writeframes(b'\0\0'*16)
        items=[b.getvalue(),riff(b'WEBP',[(b'VP8L',b'abc')]),riff(b'AVI ',[(b'LIST',b'movi')])]
        self.assertEqual({x.suffix:x.read_bytes() for x in self.carve(b'NOISE'.join(items))},dict(zip(['.wav','.webp','.avi'],items)))
    def test_riff_bad_length(self): self.assertEqual(self.carve(b'RIFF'+struct.pack('<I',10000)+b'WAVEjunk'),[])
    def test_gif(self):
        gif=bytes.fromhex('47494638396101000100800000000000ffffff2c00000000010001000002024401003b')
        self.assertEqual(self.carve(b'x'+gif+b'x')[0].read_bytes(),gif)
    def test_gif_truncated(self): self.assertEqual(self.carve(b'GIF89a'+b'\0'*30),[])
    def test_mp4(self):
        v=box(b'ftyp',b'isom\0\0\0\0')+box(b'mdat',b'example')+box(b'moov',b'index')
        files=self.carve(b'padding'+v+b'padding'); self.assertEqual(len(files),1); self.assertEqual(files[0].read_bytes(),v)
    def test_mp4_missing_moov(self): self.assertEqual(self.carve(box(b'ftyp',b'isom\0\0\0\0')+box(b'mdat',b'abc')),[])
    def test_sqlite_carve(self):
        p=self.p/'db'; c=sqlite3.connect(p); c.execute('create table x(y)'); c.commit(); c.close(); data=p.read_bytes(); self.assertEqual(self.carve(b'noise'+data+b'noise')[0].read_bytes(),data)
    def test_sqlite_signature_cross_chunk(self):
        p=self.p/'db'; c=sqlite3.connect(p); c.execute('create table x(y)'); c.commit(); c.close(); data=p.read_bytes(); self.assertEqual(self.carve(b'x'*(4*E.MIB-12)+data)[0].read_bytes(),data)
    def test_btree_residue(self):
        p=self.p/'db'; c=sqlite3.connect(p); c.execute('pragma secure_delete=off'); c.execute('create table x(y)'); c.executemany('insert into x values (?)', [('SYNTHETIC_FREEBLOCK_'+'A'*100,),('KEEP_'+'B'*100,),('KEEP_'+'C'*100,)]); c.commit(); c.execute('delete from x where rowid=2'); c.commit(); c.close(); report=E.analyze_sqlite(p,self.p/'analysis'); text=(self.p/'analysis/fragmentos.csv').read_text(); self.assertIn('btree_',text); self.assertIn('BBBBBBBBBBBBBBBB',text)
    def test_ext_probe(self):
        p=self.p/'ext.raw'; b=bytearray(4096); struct.pack_into('<II',b,1024,128,32); struct.pack_into('<I',b,1048,2); b[1080:1082]=b'\x53\xef'; p.write_bytes(b); c=A.inspect_image(p,self.out,silent); self.assertEqual(self.read(c/'sistemas.json')['detecciones'][0]['bloque_bytes'],4096); self.assertTrue(self.read(c/'caso.json')['origen_sin_cambios'])
    def test_f2fs_probe(self):
        p=self.p/'f2fs.raw'; b=bytearray(4096); struct.pack_into('<I',b,1024,0xf2f52010); struct.pack_into('<I',b,1040,12); p.write_bytes(b); c=A.inspect_image(p,self.out,silent); self.assertEqual(self.read(c/'sistemas.json')['detecciones'][0]['tipo'],'F2FS')
    def test_mbr_partition(self):
        b=bytearray(8192); b[510:512]=b'\x55\xaa'; b[450]=0x83; struct.pack_into('<II',b,454,4,12); self.assertEqual(A.partition_candidates(io.BytesIO(b),len(b),512),[0,2048])
    def test_catalog_duplicates_and_cache(self):
        src=self.p/'src'; (src/'cache').mkdir(parents=True); (src/'cache/a.jpg').write_bytes(b'abc'); (src/'b.jpg').write_bytes(b'abc'); c=A.catalog(src,self.out,silent); self.assertEqual(self.read(c/'resumen.json')['categorias'],{'imagen':2}); self.assertIn('ruta_cache_o_miniatura',(c/'cronologia.csv').read_text()); self.assertEqual(len((c/'duplicados.csv').read_text().splitlines()),3)
    def test_catalog_separate(self):
        src=self.p/'src'; src.mkdir(); self.assertRaises(ValueError,A.catalog,src,src/'out')
    def test_photorec_command(self):
        cmd=A.build_commands('photorec','photorec','a.raw',self.out)[0][1]; self.assertIn('/cmd',cmd); self.assertIn('partition_none',cmd[-1])
    def test_aleapp_command(self):
        src=self.p/'src'; src.mkdir(); cmd=A.build_commands('aleapp','aleapp.py',src,self.out)[0][1]; self.assertEqual(cmd[:2],[sys.executable,'aleapp.py']); self.assertIn('fs',cmd)
    def test_fqlite_command(self):
        with patch.object(A,'resolve_program',return_value='java'):
            cmd=A.build_commands('fqlite','headless.jar','test.db',self.out)[0][1]; self.assertEqual(cmd[:3],['java','-jar','headless.jar']); self.assertIn('--json',cmd)
    def test_tsk_command(self):
        with patch.object(A,'resolve_program',side_effect=lambda x:x):
            commands=A.build_commands('tsk','/tools/mmls','disk.raw',self.out,2048,4096); self.assertEqual(len(commands),4); self.assertIn('2048',commands[2][1]); self.assertIn('-d',commands[2][1]); self.assertIn('4096',commands[2][1])
    def test_external_real_subprocess_simulated_tool(self):
        if os.name=='nt': self.skipTest('Simulador de ejecutable POSIX')
        p=self.p/'image.jpg'; p.write_bytes(b'example'); tool=self.p/'mock_exiftool'; tool.write_text('#!'+sys.executable+'\nprint("synthetic external output")\n'); tool.chmod(0o700)
        case=A.run_external('exiftool',str(tool),p,self.out,silent); self.assertTrue(self.read(case/'caso.json')['origen_sin_cambios']); self.assertIn('synthetic external output',(case/'exiftool.txt').read_text())
    def test_external_failure(self):
        if os.name=='nt': self.skipTest('Simulador POSIX')
        p=self.p/'image.jpg'; p.write_bytes(b'example'); tool=self.p/'mock'; tool.write_text('#!'+sys.executable+'\nraise SystemExit(7)\n'); tool.chmod(0o700); case=A.run_external('exiftool',str(tool),p,self.out,silent); self.assertEqual(self.read(case/'caso.json')['estado'],'completo_con_errores')
    def test_inspect_cancel(self):
        p=self.p/'file'; p.write_bytes(b'abc'); e=threading.Event(); e.set(); c=A.inspect_image(p,self.out,silent,e); self.assertEqual(self.read(c/'caso.json')['estado'],'cancelado')
if __name__=='__main__': unittest.main()
