import unittest, tempfile, shutil, sqlite3, json, subprocess
from pathlib import Path
from unittest.mock import patch
import local_selftest as S, setup_core

class V21(unittest.TestCase):
    def test_sqlite(self):
        with tempfile.TemporaryDirectory() as p:
            self.assertIn('correctas',S.sqlite_test(Path(p)))
    def test_no_video(self):
        with patch('local_selftest.multimedia.executable',side_effect=ValueError('missing')):
            r=S.run()
        self.assertEqual(r['resultados']['FFmpeg + FFprobe']['estado'],'omitido')
        self.assertEqual(r['resultados']['SQLite']['estado'],'correcto')
    def test_failure_report(self):
        with patch('local_selftest.sqlite_test',side_effect=ValueError('bad')),patch('local_selftest.multimedia.executable',side_effect=ValueError('missing')):
            r=S.run()
        self.assertEqual(r['resultados']['SQLite']['estado'],'error')
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg no disponible')
    def test_video_real(self):
        with tempfile.TemporaryDirectory() as p:
            self.assertIn('5/5',S.video_test(Path(p),{}))
    def test_nonzero_process(self):
        with patch('local_selftest.subprocess.run',return_value=subprocess.CompletedProcess([],1,b'',b'error prueba')):
            with self.assertRaisesRegex(RuntimeError,'error prueba'):S.run_checked(['test'])
    def test_packaging(self):
        self.assertIn('local_selftest.py',setup_core.FILES)
        self.assertIn('Autoprueba.bat',setup_core.FILES)
    def test_report_json(self):
        with patch('local_selftest.multimedia.executable',side_effect=ValueError('missing')):
            r=S.run()
        self.assertEqual(json.loads(json.dumps(r))['tipo'],'autoprueba_sintetica')

    def test_dependency_counts(self):
        import dependency_health as H
        r={str(i):{'estado':s} for i,s in enumerate(('verificado','verificado','error','incompleto','solo_localizado','api_verificada','no_localizado'))}
        self.assertEqual(H.summarize(r),{'verificados':2,'no_localizados':1,'requieren_revision':4})
