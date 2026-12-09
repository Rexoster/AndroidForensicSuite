import json, shutil, subprocess, tempfile, threading, unittest
from pathlib import Path
import engine, video_lab

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg y FFprobe no instalados')
class VideoLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.base=Path(cls.tmp.name); cls.root=cls.base/'source'; cls.root.mkdir(); cls.out=cls.base/'output'; cls.out.mkdir(); cls.clip=cls.root/'clip.mp4'; cls.cfg={}
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=160x120:r=10:d=1','-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','mpeg4','-c:a','aac','-threads','1','-shortest',str(cls.clip)],check=True)
        cls.initial=engine.sha256(cls.clip)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_probe(self):
        d=video_lab.diagnose(self.root,self.clip.name,self.cfg); self.assertTrue(d['legible']); self.assertEqual({s['codec_type'] for s in d['streams']},{'audio','video'})
    def test_remux(self):
        case,d=video_lab.derive(self.root,self.clip.name,self.out,self.cfg); self.assertEqual(d['estado'],'derivado_decodificable_integridad_origen_verificada',d); self.assertEqual(engine.sha256(case/d['archivo']),d['sha256_derivado']); self.assertEqual(engine.sha256(self.clip),self.initial); self.assertFalse((case/'provisional.mkv').exists())
    def test_audio(self):
        case,d=video_lab.derive(self.root,self.clip.name,self.out,self.cfg,'audio'); self.assertEqual(d['estado'],'derivado_decodificable_integridad_origen_verificada',d); self.assertEqual((case/d['archivo']).read_bytes()[:4],b'RIFF'); self.assertEqual(engine.sha256(self.clip),self.initial)
    def test_bad(self):
        p=self.root/'bad.mp4'; p.write_bytes(b'not a video'); case,d=video_lab.derive(self.root,p.name,self.out,self.cfg); self.assertEqual(d['estado'],'error'); self.assertFalse((case/'video_derivado.mkv').exists()); self.assertFalse((case/'provisional.mkv').exists()); self.assertEqual(p.read_bytes(),b'not a video')
    def test_output_inside(self):
        with self.assertRaises(ValueError):video_lab.derive(self.root,self.clip.name,self.root/'output',self.cfg)
    def test_invalid_operation(self):
        with self.assertRaises(ValueError):video_lab.derive(self.root,self.clip.name,self.out,self.cfg,'invalid')
    def test_cancel_before(self):
        flag=threading.Event(); flag.set()
        with self.assertRaises(engine.Cancelled):video_lab.derive(self.root,self.clip.name,self.out,self.cfg,cancel=flag)
    def test_fragmented_truncated(self):
        p=self.root/'fragmented.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=160x120:r=10:d=4','-c:v','mpeg4','-g','10','-threads','1','-movflags','frag_keyframe+empty_moov',str(p)],check=True)
        b=p.read_bytes(); off=b.rfind(b'moof')-4; self.assertGreater(off,0); p.write_bytes(b[:off]); h=engine.sha256(p)
        case,d=video_lab.derive(self.root,p.name,self.out,self.cfg); self.assertEqual(d['estado'],'derivado_decodificable_integridad_origen_verificada',d); self.assertEqual(engine.sha256(p),h)
        # This is a partial, self-contained fragmented stream, not a recovery of the missing bytes.
        q=video_lab.diagnose(case,d['archivo'],self.cfg); self.assertLess(float(q['format']['duration']),4.0)
