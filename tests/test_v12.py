import io, json, shutil, struct, subprocess, tempfile, threading, unittest
from pathlib import Path
import engine, fs_metadata, fragment_lab, case_stats, setup_core

def put(b,offset,n,size=4):b[offset:offset+size]=n.to_bytes(size,'little')

class MetadataTests(unittest.TestCase):
    def test_ext_groups(self):
        raw=bytearray(64*1024); b=memoryview(raw)[1024:2048]
        for o,n in [(0,32),(4,64),(12,25),(16,20),(20,1),(24,0),(32,64),(40,32),(76,1),(92,4),(96,0x40)]:put(b,o,n)
        put(b,56,0xef53,2);put(b,88,128,2)
        g=memoryview(raw)[2048:2080];put(g,0,3);put(g,4,4);put(g,8,5)
        d=fs_metadata.ext_details(io.BytesIO(raw),0,len(raw));self.assertEqual(d['grupos'],1);self.assertTrue(d['grupos_muestra'][0]['rangos_coherentes']);self.assertTrue(d['journal'])
    def test_ext_truncated(self):
        raw=bytearray(2048);b=memoryview(raw)[1024:];put(b,56,0xef53,2);put(b,4,900);put(b,32,64)
        self.assertEqual(fs_metadata.ext_details(io.BytesIO(raw),0,len(raw))['estado'],'geometria_inconsistente_o_truncada')
    def test_ext_partition_boundary(self):self.assertIsNone(fs_metadata.ext_details(io.BytesIO(bytes(2048)),0,1024))
    def test_f2fs_duplicate(self):
        b=bytearray(124);put(b,0,0xf2f52010);put(b,4,1,2)
        for o,n in [(8,9),(12,3),(16,12),(20,9),(36,4096),(48,6),(52,1),(56,1),(60,1),(64,1),(68,2),(72,512),(76,512),(80,1024),(84,1536),(88,2048),(92,2560)]:put(b,o,n,8 if o==36 else 4)
        raw=bytearray(5244);raw[1024:1148]=b;raw[5120:5244]=b
        d=fs_metadata.f2fs_details(io.BytesIO(raw),0,4096*4096);self.assertTrue(d['copias_geometria_coincidente']);self.assertTrue(d['superbloque_primario']['geometria_coherente']);raw[5120]=0;self.assertFalse(fs_metadata.f2fs_details(io.BytesIO(raw),0,4096*4096)['copias_geometria_coincidente'])
    def test_bad_f2fs(self):self.assertIsNone(fs_metadata.f2fs_details(io.BytesIO(bytes(2048)),0,2048))
    def test_stats(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'a.jpg').write_bytes(b'123');(p/'b.mp4').write_bytes(b'12345');(p/'r.json').write_bytes(b'{}')
            x=case_stats.summarize(p);self.assertEqual(x['archivos'],3);self.assertEqual(x['bytes'],10);self.assertEqual(x['categorias'],{'imagen':1,'video':1,'reporte':1})
    def test_stats_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a').touch();c=threading.Event();c.set()
            with self.assertRaises(engine.Cancelled):case_stats.summarize(d,c)
    def test_installer_files(self):
        for name in ('fragment_lab.py','fs_metadata.py','stats_view.py','case_stats.py'):self.assertIn(name,setup_core.FILES)
    def test_box_invalid(self):
        with self.assertRaises(ValueError):list(fragment_lab.boxes(io.BytesIO(b'\x00\x00\x00\x30mdat'),0,8))

@unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg no instalado')
class FragmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.src=self.p/'src';self.src.mkdir();self.out=self.p/'out';self.out.mkdir();clip=self.p/'clip.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=10:duration=3','-c:v','mpeg4','-g','10','-threads','1','-movflags','frag_keyframe+empty_moov+default_base_moof',str(clip)],check=True)
        raw=clip.read_bytes(); top=list(fragment_lab.boxes(io.BytesIO(raw),0,len(raw)));end=top[1][2];(self.src/'init.mp4').write_bytes(raw[:end]);n=0
        for i,(kind,a,b) in enumerate(top):
            if kind==b'moof':
                n+=1;(self.src/f'{100-n}.m4s').write_bytes(raw[a-8:top[i+1][2]])
        self.assertEqual(n,3)
    def tearDown(self):self.tmp.cleanup()
    def test_real_assembly(self):
        hashes={p.name:engine.sha256(p) for p in self.src.iterdir()};case=fragment_lab.assemble(self.src,self.out);r=json.loads((case/'fragmentos.json').read_text());self.assertEqual(r['estado'],'derivado_decodificable',r);self.assertEqual(r['secuencias'],[1,2,3]);self.assertEqual(r['fotogramas'],30);self.assertEqual(r['sha256'],engine.sha256(case/'ensamblado.mp4'));self.assertEqual(hashes,{p.name:engine.sha256(p) for p in self.src.iterdir()})
    def test_gap_rejected(self):
        (self.src/'98.m4s').unlink()
        with self.assertRaisesRegex(ValueError,'huecos'):fragment_lab.assemble(self.src,self.out)
    def test_duplicate_rejected(self):
        shutil.copy2(self.src/'99.m4s',self.src/'duplicate.m4s')
        with self.assertRaisesRegex(ValueError,'duplicadas'):fragment_lab.assemble(self.src,self.out)
    def test_bad_init(self):
        (self.src/'init.mp4').write_bytes(b'bad')
        with self.assertRaises(ValueError):fragment_lab.assemble(self.src,self.out)
    def test_inside_rejected(self):
        with self.assertRaises(ValueError):fragment_lab.assemble(self.src,self.src/'out')
