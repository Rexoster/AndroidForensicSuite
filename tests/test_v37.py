import tempfile, unittest, sys
from pathlib import Path
from unittest.mock import patch
import setup_core as C

class ReviewedInstall(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_no_approval_no_launch(self):
        with self.assertRaises(ValueError):C.reviewed_launch(self.root,sys.executable)
    def test_launch_requires_complete_install(self):
        with self.assertRaises(ValueError):C.reviewed_launch(self.root,sys.executable,approved=True)
    def test_launch_uses_running_interpreter_and_complete_copy(self):
        dest=self.root/'app';C.copy_app(Path(C.__file__).parent,dest)
        # Some Linux Python installations are symlinks; the Windows launcher rejects reparse points.
        with patch('trust_review.plain_path',return_value=True):
            self.assertEqual(C.reviewed_launch(dest,sys.executable,approved=True),[sys.executable,str(dest/'app.py')])
            (dest/'engine.py').unlink()
            with self.assertRaises(ValueError):C.reviewed_launch(dest,sys.executable,approved=True)
    def test_register_without_execution(self):
        tool=self.root/'adb.exe';tool.write_bytes(b'synthetic non executable')
        with patch('subprocess.run',side_effect=AssertionError('execution')),patch('subprocess.Popen',side_effect=AssertionError('execution')):
            r=C.register_reviewed_tool('adb',tool,approved=True,base=self.root/'config')
        self.assertTrue(Path(r['adb']).samefile(tool))
    def test_reject_unapproved_and_wrong_tool(self):
        tool=self.root/'unknown.exe';tool.write_bytes(b'x')
        with self.assertRaises(ValueError):C.register_reviewed_tool('adb',tool)
        with self.assertRaises(ValueError):C.register_reviewed_tool('adb',tool,approved=True)
