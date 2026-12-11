import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import dependency_remove as R
import setup_core as C

class Ownership(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.base=Path(t.name).resolve()
        self.root=self.base/'tools'/'fqlite'/('a'*20);self.root.mkdir(parents=True)
        self.jar=self.root/'fqlite-headless-5.jar';self.jar.write_bytes(b'test')
    def record(self):R.record_archive(self.base,'fqlite',self.jar,set())
    def test_preexisting(self):
        R.record_archive(self.base,'fqlite',self.jar,{self.root.name})
        self.assertFalse(R.eligible(self.base,'fqlite'))
        with self.assertRaises(ValueError):R.remove(self.base,'fqlite',approved=True)
        self.assertTrue(self.jar.exists())
    def test_remove_owned(self):
        self.record();other=self.base/'case.raw';other.write_bytes(b'evidence')
        self.assertTrue(R.eligible(self.base,'fqlite'))
        R.remove(self.base,'fqlite',approved=True)
        self.assertFalse(self.root.exists());self.assertEqual(other.read_bytes(),b'evidence');self.assertFalse(R.eligible(self.base,'fqlite'))
    def test_changed_file(self):
        self.record();self.jar.write_bytes(b'new')
        with self.assertRaises(ValueError):R.remove(self.base,'fqlite',approved=True)
        self.assertTrue(self.jar.exists())
    def test_added_file(self):
        self.record();(self.root/'user.txt').write_bytes(b'user')
        with self.assertRaises(ValueError):R.remove(self.base,'fqlite',approved=True)
        self.assertTrue(self.jar.exists())
    def test_cancel(self):
        self.record()
        with self.assertRaises(ValueError):R.remove(self.base,'fqlite')
        self.assertTrue(self.jar.exists())
    def test_external_path(self):
        with self.assertRaises(ValueError):R.record_archive(self.base,'fqlite',self.base/'elsewhere',set())
    def test_changed_winget(self):
        R.save(self.base,'adb',{'tipo':'winget','identidad':'old','estado':'instalado'})
        with patch.object(R,'winget_state',return_value='new'),patch('subprocess.run') as run:
            with self.assertRaises(ValueError):R.remove(self.base,'adb',approved=True)
            run.assert_not_called()
    def test_python_protected(self):
        R.save(self.base,'pillow',{'tipo':'winget','estado':'instalado'})
        self.assertFalse(R.eligible(self.base,'pillow'))
    def test_packaged(self):self.assertIn('dependency_remove.py',C.FILES)
