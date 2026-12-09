import shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import dependency_health as H, video_lab as V, engine as E, setup_core

class V20(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name); self.src=self.root/'src'; self.src.mkdir(); self.video=self.src/'x.mp4'; self.video.write_bytes(b'lab'); self.out=self.root/'out'
    def test_health_no_path(self):
        self.assertEqual(H.inspect('adb','')['estado'],'no_localizado')
    def test_health_version(self):
        def run(args,**kw):
            self.assertEqual(args,['/tool/adb','version']); self.assertFalse(kw['shell']); self.assertEqual(kw['timeout'],8)
            return subprocess.CompletedProcess(args,0,'Android Debug Bridge version 1.0.41','')
        self.assertEqual(H.inspect('adb','/tool/adb',run=run)['estado'],'verificado')
    def test_health_bad_binary(self):
        def run(args,**kw): raise OSError('DLL missing')
        self.assertEqual(H.inspect('exiftool','/tool',run=run)['estado'],'error')
    def test_health_empty_version(self):
        self.assertEqual(H.version_check('/tool',[],lambda a,**k:subprocess.CompletedProcess(a,0,'',''))['estado'],'error')
    def test_health_ffmpeg_missing(self):
        def resolve(config,name):
            if name=='ffplay':raise ValueError('missing')
            return '/tools/'+name
        with patch('dependency_health.M.executable',side_effect=resolve):
            r=H.inspect('ffprobe','/tools/ffprobe',run=lambda a,**k:subprocess.CompletedProcess(a,0,'version',''))
        self.assertEqual(r['estado'],'incompleto'); self.assertEqual(r['pruebas']['ffplay']['estado'],'error')
    def test_health_unverified(self):
        self.assertEqual(H.inspect('photorec','/tool')['estado'],'solo_localizado')
    def test_health_pillow(self):
        try: import PIL
        except ImportError: self.skipTest('Pillow no disponible')
        self.assertEqual(H.inspect('pillow','Módulo PIL')['estado'],'verificado')
    def fake(self,states,modify=False):
        seen=[]
        def derive(root,rel,out,config,operation,cancel):
            seen.append(operation); c=out/operation; c.mkdir(); state=states[len(seen)-1]; result={'estado':state,'recodificado':operation=='transcode'}
            if state.startswith('derivado_'):
                (c/'video.mkv').write_bytes(b'derived'); result.update(archivo='video.mkv',sha256_derivado=E.sha256(c/'video.mkv'))
            if modify: self.video.write_bytes(b'changed')
            return c,result
        return seen,derive
    def test_repair_fallback(self):
        seen,fake=self.fake(['error','derivado_decodificable_integridad_origen_verificada'])
        with patch('video_lab.derive',side_effect=fake): c,r=V.repair_auto(self.src,self.video.name,self.out,{})
        self.assertEqual(seen,['remux','transcode']); self.assertEqual(r['metodo'],'transcode'); self.assertTrue((c/r['archivo']).is_file()); self.assertEqual(self.video.read_bytes(),b'lab')
    def test_repair_failure(self):
        seen,fake=self.fake(['error','error'])
        with patch('video_lab.derive',side_effect=fake): c,r=V.repair_auto(self.src,self.video.name,self.out,{})
        self.assertEqual(r['estado'],'sin_derivado_validado'); self.assertEqual(len(r['intentos']),2); self.assertNotIn('archivo',r)
    def test_repair_cancel(self):
        seen,fake=self.fake(['cancelado'])
        with patch('video_lab.derive',side_effect=fake): c,r=V.repair_auto(self.src,self.video.name,self.out,{})
        self.assertEqual(r['estado'],'cancelado'); self.assertEqual(seen,['remux'])
    def test_repair_changed(self):
        seen,fake=self.fake(['error'],True)
        with patch('video_lab.derive',side_effect=fake): c,r=V.repair_auto(self.src,self.video.name,self.out,{})
        self.assertEqual(r['estado'],'error'); self.assertEqual(seen,['remux'])
    def test_repair_separate(self):
        with self.assertRaises(ValueError): V.repair_auto(self.src,self.video.name,self.src/'bad',{})
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg no disponible')
    def test_repair_real(self):
        self.video.unlink(); subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=10:duration=1','-c:v','mpeg4','-threads','1',str(self.video)],check=True)
        before=E.sha256(self.video); c,r=V.repair_auto(self.src,self.video.name,self.out,{})
        self.assertEqual(r['metodo'],'remux',r); self.assertEqual(len(r['intentos']),1); self.assertEqual(E.sha256(self.video),before); self.assertEqual(E.sha256(c/r['archivo']),r['sha256_derivado'])
    def test_installer(self): self.assertIn('dependency_health.py',setup_core.FILES)
