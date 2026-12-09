import io, tempfile, subprocess, unittest, shutil, threading, hashlib
from pathlib import Path
import formats, engine, multimedia

class MediaTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def element(self,k,p):return bytes.fromhex(k)+bytes([128+len(p)])+p
    def fixture(self,doc=b'webm'):
        e=self.element; return e('1a45dfa3',e('4282',doc))+e('18538067',e('1549a966',b'x')+e('1654ae6b',b'x')+e('1f43b675',b'x'))
    def test_finite_ebml(self):
        for doc,kind in [(b'webm','webm'),(b'matroska','mkv')]:
            b=self.fixture(doc); self.assertEqual(formats.ebml_end(io.BytesIO(b),0,len(b),None,engine.check),(len(b),kind))
    def test_unknown_size(self):
        b=self.fixture(); off=b.index(bytes.fromhex('18538067'))+4; b=b[:off]+b'\xff'+b[off+1:]; self.assertEqual(formats.ebml_end(io.BytesIO(b),0,len(b),None,engine.check),(None,None))
    def test_truncated(self):
        b=self.fixture()[:-1]; self.assertEqual(formats.ebml_end(io.BytesIO(b),0,len(b),None,engine.check),(None,None))
    def test_bad_doctype(self):
        b=self.fixture(b'other'); self.assertEqual(formats.ebml_end(io.BytesIO(b),0,len(b),None,engine.check),(None,None))
    def test_carve_and_preserve(self):
        b=self.fixture(); p=self.root/'input.raw'; p.write_bytes(b'prefix'+b+b'suffix'); h=engine.sha256(p); result=engine.carve_image(p,self.root/'cases',log=lambda _:None); f=list((result/'recuperados').glob('*.webm'));self.assertEqual(len(f),1);self.assertEqual(f[0].read_bytes(),b);self.assertEqual(engine.sha256(p),h)
    def test_path_escape(self):
        with self.assertRaises(ValueError):multimedia.source_video(self.root,'../other.mp4')
    def test_forced_demuxer(self):
        self.assertEqual(multimedia.input_args(Path('x.webm')),['-protocol_whitelist','file','-f','matroska','-i','x.webm'])
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg no instalado')
    def test_actual_mp4(self):
        p=self.root/'clip.mp4'; exe=shutil.which('ffmpeg'); subprocess.run([exe,'-v','error','-f','lavfi','-i','color=c=blue:s=160x120:r=12:d=2','-c:v','mpeg4','-threads','1',str(p)],check=True); h=engine.sha256(p)
        frame=multimedia.frames(self.root,p.name,exe);self.assertEqual(len(frame),1); self.assertTrue(frame[0].startswith(b'P6\n480 270\n255\n'))
        clip=multimedia.frames(self.root,p.name,exe,0,True);self.assertGreater(len(clip),1); self.assertLessEqual(len(clip),32);self.assertEqual(engine.sha256(p),h)
        with self.assertRaises(ValueError):multimedia.frames(self.root,p.name,exe,float('nan'))
        cancel=threading.Event();cancel.set()
        with self.assertRaises(engine.Cancelled):multimedia.frames(self.root,p.name,exe,0,True,cancel)
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg no instalado')
    def test_actual_webm(self):
        exe=shutil.which('ffmpeg');p=self.root/'clip.webm';subprocess.run([exe,'-v','error','-f','lavfi','-i','color=c=red:s=160x120:r=8:d=1','-c:v','libvpx','-threads','1',str(p)],check=True); b=p.read_bytes();self.assertEqual(formats.ebml_end(io.BytesIO(b),0,len(b),None,engine.check),(len(b),'webm')); self.assertTrue(multimedia.frames(self.root,p.name,exe))
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg no instalado')
    def test_fake_video(self):
        p=self.root/'bad.mp4';p.write_bytes(b'not a movie');
        with self.assertRaises(ValueError):multimedia.frames(self.root,p.name,shutil.which('ffmpeg'))
