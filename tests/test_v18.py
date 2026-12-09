import io, unittest, tempfile, json
from pathlib import Path
import f2fs_inventory as F, engine as E
from test_v17 import fixture, put

def crc_reference(data):
    c=0xf2f52010
    for x in data:
        c ^= x
        for _ in range(8): c=(c>>1) ^ (0xedb88320 if c&1 else 0)
    return c

def page(version,*,bits=0,flags=0,count=4):
    b=bytearray(4096)
    for off,v,size in ((0,version,8),(8,1000,8),(16,100,8),(132,flags,4),(136,count,4),(140,1,4),(144,5,4),(148,3,4),(156,64,4),(160,64,4),(164,4092,4)):
        put(b,off,v,size)
    b[192]=bits;b[256]=bits
    put(b,4092,crc_reference(b[:4092]));return b

def pack(raw,which,p):
    start=(512+which*512)*4096; raw[start:start+4096]=p
    count=int.from_bytes(p[136:140],'little')
    if 3<=count<=512:raw[start+(count-1)*4096:start+count*4096]=p

class V18(unittest.TestCase):
    def inspect(self,raw,start=0,limit=1):
        rows=[];r=F.inspect(io.BytesIO(raw),0,len(raw),rows.append,start,limit);return r,rows
    def test_crc_vector(self):self.assertEqual(F.crc32_raw(b'123456789'),0x1657a0c3)
    def test_select_newer(self):
        r=fixture();pack(r,0,page(3));pack(r,1,page(4,bits=128));result,rows=self.inspect(r)
        self.assertTrue(result['checkpoint_validado']);self.assertEqual(result['checkpoint']['copia_elegida'],1);self.assertEqual(rows[0]['copia_segun_checkpoint'],'sombra_segun_bitmap')
        self.assertFalse(result['journal_validado']);self.assertEqual(self.inspect(r,512)[1][0]['copia_segun_checkpoint'],'seleccionada_por_bitmap');self.assertEqual(self.inspect(r,1536)[1][0]['copia_segun_checkpoint'],'seleccionada_por_bitmap')
    def test_fallback_corrupt_end(self):
        r=fixture();pack(r,0,page(3));pack(r,1,page(4));r[(1024+3)*4096+200]^=1
        self.assertEqual(self.inspect(r)[0]['checkpoint']['copia_elegida'],0)
    def test_wraparound(self):
        r=fixture();pack(r,0,page((1<<64)-1));pack(r,1,page(0));self.assertEqual(self.inspect(r)[0]['checkpoint']['copia_elegida'],1)
    def test_equal_conflict(self):
        r=fixture();pack(r,0,page(5));pack(r,1,page(5,bits=128));self.assertFalse(self.inspect(r)[0]['checkpoint_validado'])
    def test_half_range_conflict(self):
        r=fixture();pack(r,0,page(0));pack(r,1,page(1<<63));self.assertFalse(self.inspect(r)[0]['checkpoint_validado'])
    def test_large_nat_not_interpreted(self):
        r=fixture();pack(r,0,page(5,flags=0x400));result,rows=self.inspect(r);self.assertTrue(result['checkpoint_validado']);self.assertEqual(rows[0]['copia_segun_checkpoint'],'indeterminada')
    def test_payload_not_interpreted(self):
        r=fixture();pack(r,0,page(5));put(r,1024+1664,1);put(r,5120+1664,1);self.assertEqual(self.inspect(r)[1][0]['copia_segun_checkpoint'],'indeterminada')
    def test_invalid_count(self):
        r=fixture();pack(r,0,page(1,count=513));self.assertFalse(self.inspect(r)[0]['checkpoint_validado'])
    def test_invalid_crc(self):
        r=fixture();pack(r,0,page(1));r[512*4096+201]^=1;self.assertFalse(self.inspect(r)[0]['checkpoint_validado'])
    def test_report_hash(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);r=fixture();pack(r,0,page(1));src=root/'test.raw';src.write_bytes(r);h=E.sha256(src)
            case=F.run(src,root/'out',limit=1);report=json.loads((case/'diagnostico_f2fs.json').read_text());self.assertTrue(report['checkpoint_validado']);self.assertEqual(E.sha256(src),h);self.assertIn('copia_segun_checkpoint',(case/'tablas_f2fs.csv').read_text(encoding='utf-8-sig'))

    @unittest.skipUnless(__import__('shutil').which('ffmpeg') and __import__('shutil').which('ffplay'),'FFmpeg/FFplay no disponibles')
    def test_real_full_playback(self):
        import subprocess, os, shutil, multimedia
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'clip.mp4'
            subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=10:duration=1','-c:v','mpeg4','-threads','1',str(src)],check=True,timeout=20)
            before=E.sha256(src)
            with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
                proc=multimedia.playback(root,src.name,shutil.which('ffplay'))
                try:self.assertEqual(proc.wait(timeout=15),0)
                finally:
                    if proc.poll() is None:proc.kill();proc.wait()
            self.assertEqual(E.sha256(src),before)
