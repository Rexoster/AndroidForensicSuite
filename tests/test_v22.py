import hashlib, json, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import ewf, setup_core, engine
from test_v06 import Backend

class V22(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/'lab.E01';self.src.write_bytes(b'synthetic container');self.out=self.root/'out';self.data=b'lab data'*1024
    def backend(self,digest=None,declared=None):
        b=Backend([self.src],self.data,declared)
        b.get_hash_value=lambda name:digest if name=='SHA256' else None
        return b
    def report(self,case):return json.loads((case/'caso.json').read_text())
    def no_raw(self):self.assertFalse(list(self.out.rglob('*.raw*')))
    def test_match(self):
        h=hashlib.sha256(self.data).hexdigest(); b=self.backend(h)
        r=self.report(ewf.verify(self.src,self.out,backend=b)); self.assertEqual(r['estado'],'completo');self.assertEqual(r['sha256_flujo'],h);self.assertFalse(r['exportado']);self.assertTrue(b.closed);self.no_raw()
    def test_no_digest(self):
        r=self.report(ewf.verify(self.src,self.out,backend=self.backend()));self.assertEqual(r['estado'],'completo_sin_digest_interno');self.assertIsNone(r['hashes_internos']['coinciden']);self.no_raw()
    def test_mismatch(self):
        with self.assertRaisesRegex(RuntimeError,'digest interno'):ewf.verify(self.src,self.out,backend=self.backend('0'*64))
        self.assertEqual(self.report(next(self.out.iterdir()))['estado'],'error');self.no_raw()
    def test_no_full_copy_space_check(self):
        with patch('ewf.shutil.disk_usage',side_effect=AssertionError('No requiere espacio RAW')):
            r=self.report(ewf.verify(self.src,self.out,backend=self.backend()))
        self.assertTrue(r['origen_sin_cambios']);self.no_raw()
    def test_truncated(self):
        with self.assertRaisesRegex(RuntimeError,'incompleta'):ewf.verify(self.src,self.out,backend=self.backend(declared=len(self.data)+1))
        self.no_raw()
    def test_extra_data(self):
        with self.assertRaisesRegex(RuntimeError,'superior'):ewf.verify(self.src,self.out,backend=self.backend(declared=10))
        self.no_raw()
    def test_cancel(self):
        e=threading.Event();e.set();r=self.report(ewf.verify(self.src,self.out,cancel=e,backend=self.backend()));self.assertEqual(r['estado'],'cancelado');self.no_raw()
    def test_changed(self):
        b=self.backend();old=b.close
        def change():old();self.src.write_bytes(b'changed')
        b.close=change
        with self.assertRaisesRegex(RuntimeError,'cambiaron'):ewf.verify(self.src,self.out,backend=b)
        self.no_raw()
    def test_link(self):
        link=self.root/'link.E01'
        try:link.symlink_to(self.src)
        except OSError:self.skipTest('symlink not allowed')
        with self.assertRaises(ValueError):ewf.verify(link,self.out,backend=self.backend())
    def test_segment_link(self):
        link=self.root/'lab.E02'
        try:link.symlink_to(self.src)
        except OSError:self.skipTest('symlink not allowed')
        b=self.backend();b.paths.append(link)
        with self.assertRaises(ValueError):ewf.verify(self.src,self.out,backend=b)
    def test_version(self):self.assertEqual(engine.VERSION,'0.40.0');self.assertEqual(setup_core.VERSION,'0.40');self.assertIn('ewf.py',setup_core.FILES)
