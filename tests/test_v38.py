import contextlib, io, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import startup_checked as S
import setup_core as C

class StartupDiagnostics(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    def run_logged(self, mode):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc=S.main(mode,self.root,self.root/'logs')
        return rc, next((self.root/'logs').glob('*.txt')).read_text(encoding='utf-8')
    def test_visible_failure(self):
        (self.root/'app.py').write_text('raise RuntimeError("synthetic startup failure")')
        rc,log=self.run_logged('app');self.assertEqual(rc,1);self.assertIn('synthetic startup failure',log)
    def test_success(self):
        (self.root/'setup_gui.py').write_text('print("synthetic setup")')
        rc,log=self.run_logged('setup');self.assertEqual(rc,0);self.assertIn('synthetic setup',log)
    def test_nonzero_exit(self):
        (self.root/'app.py').write_text('raise SystemExit(7)')
        rc,log=self.run_logged('app');self.assertEqual(rc,7);self.assertIn('Resultado: 7',log)
    def test_missing_entry(self):
        rc,log=self.run_logged('app');self.assertEqual(rc,1);self.assertIn('Falta el archivo',log)
    def test_invalid_mode(self):
        rc,log=self.run_logged('other');self.assertEqual(rc,1);self.assertIn('Modo de inicio no permitido',log)
    def test_batch_guard_and_package(self):
        root=Path(C.__file__).parent
        bat=(root/'Arranque_Windows.bat').read_text().lower()
        self.assertIn('--id python.python.3.13 --exact --source winget --interactive',bat)
        self.assertIn('pause',bat);self.assertIn('revision independiente',bat)
        self.assertNotIn('--ignore-security-hash',bat);self.assertNotIn('--silent',bat)
        self.assertLess(bat.index('fueron revisados y autorizados'),bat.index(' -e '))
        for name in ('startup_checked.py','Arranque_Windows.bat','Instalar.bat','Iniciar.bat'):self.assertIn(name,C.FILES)
