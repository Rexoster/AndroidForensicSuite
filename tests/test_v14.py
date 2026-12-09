import io, json, shutil, struct, subprocess, tempfile, threading, unittest
from pathlib import Path
import engine as E, fragment_lab as F, mp4_prefix as P, setup_core

class PrefixChecks(unittest.TestCase):
    def test_missing_header(self):
        with self.assertRaisesRegex(ValueError,'ftyp'):P.plan(io.BytesIO(b'\0\0\0\x08mdat'),8)
    def test_extended_truncation(self):
        with self.assertRaises(ValueError):P.box_at(io.BytesIO(b'\0\0\0\x01ftyp'),0,8)
    def test_size_zero(self):
        with self.assertRaises(ValueError):P.box_at(io.BytesIO(b'\0\0\0\0mdat'),0,8)
    def test_install(self):self.assertIn('mp4_prefix.py',setup_core.FILES)

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg no disponible')
class RealPrefix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.p=Path(cls.tmp.name);clip=cls.p/'clip.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=10:duration=3','-c:v','mpeg4','-g','10','-threads','1','-movflags','frag_keyframe+empty_moov+default_base_moof',str(clip)],check=True)
        cls.raw=clip.read_bytes();cls.top=list(F.boxes(io.BytesIO(cls.raw),0,len(cls.raw)));cls.moofs=[i for i,(k,a,b) in enumerate(cls.top) if k==b'moof'];assert len(cls.moofs)==3
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_complete(self):
        p=P.plan(io.BytesIO(self.raw),len(self.raw));self.assertEqual([x['secuencia'] for x in p['fragmentos']],[1,2,3]);self.assertEqual(p['motivo_fin'],'indice_final_omitido')
    def test_partial_plan(self):
        i=self.moofs[-1];end=self.top[i+1][2]-17;data=self.raw[:end];p=P.plan(io.BytesIO(data),len(data));self.assertEqual(len(p['fragmentos']),2);self.assertGreater(p['bytes_omitidos'],0);self.assertEqual(p['bytes_derivado'],self.top[i][1]-8)
    def test_no_complete_segment(self):
        end=self.top[self.moofs[0]+1][2]-17
        with self.assertRaisesRegex(ValueError,'ningún segmento'):P.plan(io.BytesIO(self.raw[:end]),end)
    def test_real_rescue(self):
        src=self.p/'truncated.mp4';src.write_bytes(self.raw[:self.top[self.moofs[-1]+1][2]-17]);h=E.sha256(src);case=P.rescue(src,self.p/'out');r=json.loads((case/'rescate_mp4.json').read_text());self.assertEqual(r['estado'],'derivado_decodificable',r);self.assertEqual(r['fotogramas'],20);self.assertEqual(h,E.sha256(src));self.assertEqual(r['sha256'],E.sha256(case/'video_rescatado.mp4'));self.assertEqual((case/'video_rescatado.mp4').read_bytes(),src.read_bytes()[:r['bytes_derivado']])
    def test_sequence_break(self):
        raw=bytearray(self.raw);a=self.top[self.moofs[1]][1];b=self.top[self.moofs[1]][2];mfhd=next(x for x in F.boxes(io.BytesIO(raw),a,b) if x[0]==b'mfhd');struct.pack_into('>I',raw,mfhd[1]+4,9);r=P.plan(io.BytesIO(raw),len(raw));self.assertEqual(r['motivo_fin'],'secuencia_no_consecutiva');self.assertEqual(len(r['fragmentos']),1)
    def test_cancel(self):
        event=threading.Event();event.set()
        with self.assertRaises(E.Cancelled):P.plan(io.BytesIO(self.raw),len(self.raw),event)
    def test_error_not_published(self):
        src=self.p/'bad.mp4';src.write_bytes(b'invalid');case=P.rescue(src,self.p/'out');self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'error');self.assertFalse(list(case.glob('*.mp4')))

class InodeSampleTests(unittest.TestCase):
    def test_allocated_root_and_free_candidate(self):
        import fs_metadata as fs
        raw=bytearray(4096); off=1024+128
        struct.pack_into('<H',raw,off,0x41ed); struct.pack_into('<H',raw,off+26,2); struct.pack_into('<I',raw,off+32,0x80000);struct.pack_into('<4H',raw,off+40,0xf30a,1,4,0)
        off=1024+256;struct.pack_into('<H',raw,off,0x81a4);struct.pack_into('<I',raw,off+4,20);struct.pack_into('<I',raw,off+20,123)
        records=fs.inode_sample(io.BytesIO(raw),0,1024,1,128,b'\x02',8,0,8)
        self.assertEqual([r['inodo'] for r in records],[2,3]);self.assertTrue(records[0]['asignado_segun_bitmap']);self.assertTrue(records[0]['cabecera_extents']['coherente']);self.assertFalse(records[1]['asignado_segun_bitmap']);self.assertEqual(records[1]['tamano_regular_bytes'],20)
    def test_truncated_table(self):
        import fs_metadata as fs
        self.assertEqual(fs.inode_sample(io.BytesIO(b''),0,1024,1,128,b'\x01',1,0,1),[])
