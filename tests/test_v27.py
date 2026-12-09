"""Regression checks and an independent libext2fs-generated laboratory image."""
import io, json, os, shutil, sqlite3, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import engine as E, ewf, sqlite_lab as L, ext_recovery as R
from test_v15 import fixture

class V27(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    def test_sparse_allocated(self):
        b,i,_=fixture();b[i+42:i+44]=b'\0\0'
        v=R.ExtVolume(io.BytesIO(b),0,len(b));plan=v.plan(12)
        self.assertEqual(plan['extents'],[])
        target=self.root/'sparse';v.export(plan,target);self.assertEqual(target.read_bytes(),bytes(2500))
    def test_sparse_unallocated_rejected(self):
        b,i,_=fixture(free=True);b[i+42:i+44]=b'\0\0'
        with self.assertRaisesRegex(ValueError,'vacío'):R.ExtVolume(io.BytesIO(b),0,len(b)).plan(12)
    def test_ewf_extended_gap(self):
        with self.assertRaisesRegex(ValueError,'incompleta'):ewf.validate_segments([Path('a.E01'),Path('a.EAA')],Path('a.E01'))
    def test_ewf_unknown_suffix(self):
        with self.assertRaisesRegex(ValueError,'Extensión'):ewf.validate_segments([Path('a.E01'),Path('a.bin')],Path('a.E01'))
    def test_ewf_extended_gap_after_99(self):
        paths=[Path(f'a.E{i:02}') for i in range(1,100)]+[Path('a.EAB')]
        with self.assertRaisesRegex(ValueError,'incompleta'):ewf.validate_segments(paths,paths[0])
    def test_sqlite_new_sidecar_detected(self):
        p=self.root/'test.db';p.write_bytes(b'synthetic');d=self.root/'copy';d.mkdir()
        _,before=L.copy_inputs(p,d);Path(str(p)+'-wal').write_bytes(b'new')
        with self.assertRaisesRegex(OSError,'conjunto'):L.verify_inputs(p,before)
    def test_sqlite_relative_paths(self):
        p=self.root/'test.db';p.write_bytes(b'synthetic');d=self.root/'out';d.mkdir()
        cwd=Path.cwd()
        class Fake:
            returncode=0
            def __init__(self,args,**kw):
                assert Path(args[-2]).is_absolute() and Path(args[-2]).is_file()
                assert Path(args[4]).is_absolute() and Path(args[4]).is_file()
                assert Path(kw['cwd']).is_absolute()
                kw['stdout'].write(b'CREATE TABLE fixture(x);')
            def poll(self):return 0
        try:
            os.chdir(self.root)
            with patch('sqlite_lab.subprocess.Popen',Fake): result=L.export_recover(Path('test.db'),Path('out'),'sqlite3')
            self.assertEqual(result['estado'],'sql_candidato')
        finally:os.chdir(cwd)
    @unittest.skipUnless(shutil.which('gcc') and Path('/usr/include/ext2fs/ext2fs.h').is_file() and Path('/usr/lib/x86_64-linux-gnu/libext2fs.so').is_file(),'libext2fs de desarrollo no disponible')
    def test_ext4_real_library(self):
        exe=self.root/'fixture'; source=Path(__file__).with_name('ext4_library_fixture.c')
        subprocess.run(['gcc',str(source),'-o',str(exe),'-lext2fs','-lcom_err'],capture_output=True,check=True,timeout=30)
        for sparse in (False,True):
            with self.subTest(sparse=sparse):
                image=self.root/('sparse.img' if sparse else 'regular.img')
                with image.open('xb') as f:f.truncate(32*1024**2)
                r=subprocess.run([str(exe),str(image)]+(['sparse'] if sparse else []),capture_output=True,check=True,timeout=30)
                ino=int(r.stdout.strip());before=E.sha256(image)
                case=R.recover(image,self.root/'cases',ino,log=lambda _:None)
                report=json.loads((case/'ext4_inodo.json').read_text())
                self.assertEqual(report['estado'],'derivado_actual',report)
                self.assertEqual(report['estado_metadatos'],'crc32c_verificado_en_estructuras_leidas')
                expected=bytes(8192) if sparse else bytes(i%251 for i in range(8192))
                self.assertEqual((case/report['archivo']).read_bytes(),expected)
                self.assertEqual(E.sha256(image),before)
