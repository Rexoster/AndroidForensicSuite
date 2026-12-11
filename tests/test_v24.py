import importlib.util, json, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import fixture_checks as F, release_check as R, local_selftest as S, setup_core

class V24(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=Path(t.name)
    def test_release(self):
        r=R.run(); self.assertEqual(r['estado'],'correcto');self.assertIn('RAW dividido',r['pruebas']);self.assertEqual(r['version'],'0.41.0')
    def test_release_json(self):
        p=self.root/'out.json';self.assertEqual(R.main(['--release-check',str(p)]),0); self.assertEqual(json.loads(p.read_text())['estado'],'correcto')
    def test_no_overwrite(self):
        p=self.root/'out.json';p.write_text('original');
        with self.assertRaises(FileExistsError): R.main(['--release-check',str(p)])
        self.assertEqual(p.read_text(),'original')
    def test_error_report(self):
        p=self.root/'out.json'
        with patch('release_check.run',side_effect=ValueError('lab error')): self.assertEqual(R.main(['--release-check',str(p)]),1)
        self.assertEqual(json.loads(p.read_text())['estado'],'error')
    def test_fixture_omission(self):
        with patch('fixture_checks.tools',return_value={k:None for k in F.tools()}):
            report=S.run();self.assertTrue(all(report['resultados'][n]['estado']=='omitido' for n in ('EXT4 real','F2FS real','E01 real')))
    def test_packaging(self):
        for name in ('fixture_checks.py','release_check.py','Validar_Release_Windows.ps1'):self.assertIn(name,setup_core.FILES)
    @unittest.skipUnless(shutil.which('mke2fs') and shutil.which('debugfs'),'Faltan mke2fs/debugfs')
    def test_ext_real(self): self.assertIn('byte a byte',F.ext4_test(self.root,shutil.which('mke2fs'),shutil.which('debugfs')))
    @unittest.skipUnless(shutil.which('mkfs.f2fs'),'Falta mkfs.f2fs')
    def test_f2fs_real(self): self.assertIn('superbloques',F.f2fs_test(self.root,shutil.which('mkfs.f2fs')))
    @unittest.skipUnless(shutil.which('ewfacquirestream') and importlib.util.find_spec('pyewf'),'Faltan herramientas EWF')
    def test_ewf_real(self): self.assertIn('exportación exacta',F.ewf_test(self.root,shutil.which('ewfacquirestream')))
