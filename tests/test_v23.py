import json, tempfile, unittest, subprocess, shutil, importlib.util
from pathlib import Path
from unittest.mock import patch
import dependencies as D, setup_core as C, local_selftest as S

class V23(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=Path(t.name)
    def test_pipeline_real(self):
        self.assertIn('alteración posterior detectada',S.pipeline_test(self.root))
    @unittest.skipUnless(importlib.util.find_spec("PIL"),"Pillow no disponible")
    def test_png_valid(self):
        import io
        from PIL import Image
        with Image.open(io.BytesIO(S.sample_png())) as im:
            im.load();self.assertEqual(im.size,(1,1));self.assertEqual(im.getpixel((0,0)),(34,136,204))
    def test_failure_not_pass(self):
        with patch('local_selftest.pipeline_test',side_effect=ValueError('fixture failed')),patch('local_selftest.multimedia.executable',side_effect=ValueError('missing')),patch('dependencies.locate',return_value=''):
            r=S.run()
        self.assertEqual(r['resultados']['Integridad RAW dividida']['estado'],'error');self.assertEqual(r['resultados']['ExifTool']['estado'],'omitido')
    def test_exiftool_good_mock(self):
        with patch('local_selftest.run_checked',return_value=b'[{"FileType":"PNG","ImageWidth":1,"ImageHeight":1}]'):
            self.assertIn('identificado',S.exiftool_test(self.root,'exiftool'))
    def test_exiftool_bad_mock(self):
        with patch('local_selftest.run_checked',return_value=b'[{"FileType":"PNG","ImageWidth":2,"ImageHeight":1}]'):
            with self.assertRaises(ValueError):S.exiftool_test(self.root,'exiftool')
    @unittest.skipUnless(shutil.which('exiftool'),'ExifTool no disponible')
    def test_exiftool_real(self):
        self.assertIn('identificado',S.exiftool_test(self.root,shutil.which('exiftool')))
    def test_effective_config_priority(self):
        old=self.root/'old.exe';old.touch();new=self.root/'new.exe';new.touch(); local=self.root/'local.json';C.save_config(local,{'adb':str(old)}); C.save_config(self.root/'motores.json',{'adb':str(new)})
        self.assertEqual(D.effective_config(self.root,local)['adb'],str(new))
    def test_shared_config_persists(self):
        old=self.root/'old.exe';old.touch();new=self.root/'new.exe';new.touch();C.save_config(self.root/'v0.22'/'motores.json',{'adb':str(old)})
        with patch('setup_core.config_path',return_value=self.root/'absent.json'):
            D.persist_config({'ffprobe':str(new)},self.root)
            self.assertEqual(D.effective_config(self.root),{'adb':str(old),'ffprobe':str(new)})
    def test_stale_shared_path_falls_back(self):
        old=self.root/'old.exe';old.touch();C.save_config(self.root/'v0.22'/'motores.json',{'adb':str(old)});C.save_config(self.root/'motores.json',{'adb':str(self.root/'missing.exe')})
        self.assertEqual(D.effective_config(self.root,self.root/'missing.json')['adb'],str(old))
