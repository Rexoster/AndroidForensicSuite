import shutil, subprocess, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import engine, frame_lab, thumbnail_grid, setup_core

class CoreTests(unittest.TestCase):
    def test_png_reject_short(self):
        with self.assertRaises(ValueError):frame_lab.png_bytes(b'abc')
    def test_install_has_all_local_modules(self):
        root=Path(setup_core.__file__).parent
        with tempfile.TemporaryDirectory() as tmp:
            installed=setup_core.copy_app(root,Path(tmp)/'installed')
            for name in ('video_lab.py','frame_lab.py','thumbnail_grid.py'):
                self.assertTrue((installed/name).is_file())
            result=subprocess.run([__import__('sys').executable,'-c','import app, gallery, frame_lab, thumbnail_grid'],cwd=installed,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
    def test_invalid_interval(self):
        with self.assertRaises(ValueError):frame_lab.extract('.', 'x.mp4','/tmp',{},interval=0)

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg no instalado')
class FrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.base=Path(cls.tmp.name); cls.root=cls.base/'source'; cls.root.mkdir(); cls.out=cls.base/'out'; cls.out.mkdir(); cls.clip=cls.root/'clip.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x120:rate=10:duration=5','-c:v','mpeg4','-g','10','-threads','1','-movflags','frag_keyframe+empty_moov',str(cls.clip)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_extract_png(self):
        from PIL import Image
        h=engine.sha256(self.clip); case,d=frame_lab.extract(self.root,self.clip.name,self.out,{},interval=1,count=3)
        self.assertEqual(d['estado'],'fotogramas_decodificados',d); self.assertEqual(len(d['fotogramas']),3); self.assertEqual(engine.sha256(self.clip),h)
        for f in d['fotogramas']:
            p=case/f['archivo']; self.assertEqual(engine.sha256(p),f['sha256']); self.assertEqual(d['sha256_origen_inicial'],d['sha256_origen_final'])
            with Image.open(p) as im:self.assertEqual(im.size,(480,270)); im.verify()
    def test_truncated(self):
        p=self.root/'truncated.mp4'; b=self.clip.read_bytes(); off=b.rfind(b'moof')-4; p.write_bytes(b[:off]); h=engine.sha256(p)
        case,d=frame_lab.extract(self.root,p.name,self.out,{},interval=1,count=8)
        self.assertIn(d['estado'],('fotogramas_decodificados','parcial_decodificable'),d); self.assertGreater(len(d['fotogramas']),0); self.assertLess(len(d['fotogramas']),5); self.assertEqual(engine.sha256(p),h)
    def test_invalid_video(self):
        p=self.root/'bad.mp4'; p.write_bytes(b'invalid'); case,d=frame_lab.extract(self.root,p.name,self.out,{})
        self.assertEqual(d['estado'],'error'); self.assertFalse((case/'fotogramas').exists())
    def test_inside(self):
        with self.assertRaises(ValueError):frame_lab.extract(self.root,self.clip.name,self.root/'out',{})
    def test_cancel(self):
        c=threading.Event(); c.set()
        with self.assertRaises(engine.Cancelled):frame_lab.extract(self.root,self.clip.name,self.out,{},cancel=c)
    def test_thumbnail_video(self):
        im=thumbnail_grid.thumbnail(self.root,self.clip.name,'video',{}); self.assertLessEqual(im.width,180); self.assertLessEqual(im.height,100)
    def test_thumbnail_image(self):
        from PIL import Image
        p=self.root/'photo.png'; Image.new('RGB',(320,200),'blue').save(p)
        im=thumbnail_grid.thumbnail(self.root,p.name,'imagen',{}); self.assertLessEqual(im.width,180); self.assertLessEqual(im.height,100)
    def test_partial_motor_output(self):
        def fake(cmd,cancel,timeout,output,cap):
            output.write_bytes(bytes(frame_lab.FRAME_BYTES)+b'partial'); return 1,'','decode error'
        with patch('frame_lab.V.run',side_effect=fake):case,d=frame_lab.extract(self.root,self.clip.name,self.out,{})
        self.assertEqual(d['estado'],'parcial_decodificable',d); self.assertEqual(len(d['fotogramas']),1); self.assertEqual(d['bytes_finales_incompletos_descartados'],7)
    def test_reject_escape(self):
        with self.assertRaises(ValueError):thumbnail_grid.thumbnail(self.root,'../outside.mp4','video',{})
