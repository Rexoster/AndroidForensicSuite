import hashlib, io, json, sqlite3, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import engine as E, ewf, sqlite_snapshot, fs_metadata, video_lab, dependencies, setup_core
from test_v06 import Backend

class V13(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name);self.dest=self.p/'out'
    def ewf_backend(self,digest):
        src=self.p/'test.E01';src.write_bytes(b'container');b=Backend([src],b'actual data');b.get_hash_value=lambda name:digest if name=='MD5' else None
        return src,b
    def test_ewf_match(self):
        src,b=self.ewf_backend(hashlib.md5(b'actual data').hexdigest());case=ewf.export(src,self.dest,backend=b)
        r=json.loads((case/'hashes_internos_ewf.json').read_text());self.assertTrue(r['coinciden']);self.assertEqual((case/'imagen.raw').read_bytes(),b'actual data')
    def test_ewf_mismatch(self):
        src,b=self.ewf_backend('0'*32)
        with self.assertRaisesRegex(RuntimeError,'digest interno'):ewf.export(src,self.dest,backend=b)
        self.assertFalse(list(self.dest.rglob('*.raw*')))
    def test_ewf_missing_digest(self):
        src,b=self.ewf_backend(None);case=ewf.export(src,self.dest,backend=b);self.assertIsNone(json.loads((case/'hashes_internos_ewf.json').read_text())['coinciden'])
    def test_ewf_invalid_digest(self):
        src,b=self.ewf_backend('not a digest')
        with self.assertRaises(RuntimeError):ewf.export(src,self.dest,backend=b)
        self.assertTrue(b.closed)
    def db(self):
        db=self.p/'test.db';c=sqlite3.connect(db);self.addCleanup(c.close);c.execute('pragma journal_mode=wal');c.execute('pragma wal_autocheckpoint=0');c.execute('create table t(value)');c.commit();c.execute('insert into t values (?)',('a'*20000,));c.commit();c.execute('update t set value=?',('b'*20000,));c.commit();return db,c
    def test_snapshot_real_overflow(self):
        db,c=self.db();before=(E.sha256(db),E.sha256(str(db)+'-wal'));r=sqlite_snapshot.reconstruct(db,self.dest);self.assertEqual(r['estado'],'derivado_validado');self.assertEqual(r['integrity_check'],'ok');self.assertEqual(r['sha256'],E.sha256(self.dest/r['archivo']))
        con=sqlite3.connect((self.dest/r['archivo']).as_uri()+'?immutable=1',uri=True)
        try:self.assertEqual(con.execute('select value from t').fetchone()[0],'b'*20000)
        finally:con.close()
        self.assertEqual(before,(E.sha256(db),E.sha256(str(db)+'-wal')))
    def test_snapshot_corrupt_last_commit(self):
        db,c=self.db();copy=self.p/'copy.db';shutil.copyfile(db,copy);w=Path(str(copy)+'-wal');data=bytearray(Path(str(db)+'-wal').read_bytes());data[-1]^=1;w.write_bytes(data)
        r=sqlite_snapshot.reconstruct(copy,self.dest);self.assertEqual(r['wal']['estado'],'checksum_invalido');con=sqlite3.connect((self.dest/r['archivo']).as_uri()+'?immutable=1',uri=True)
        try:self.assertEqual(con.execute('select value from t').fetchone()[0],'a'*20000)
        finally:con.close()
    def test_snapshot_cap(self):
        db,c=self.db()
        with self.assertRaisesRegex(ValueError,'límite'):sqlite_snapshot.reconstruct(db,self.dest,max_bytes=10)
        self.assertFalse(list(self.dest.glob('*.db*')))
    def test_snapshot_no_wal(self):
        db=self.p/'x.db';db.touch();self.assertEqual(sqlite_snapshot.reconstruct(db,self.dest),{'estado':'sin_wal'})
    def test_snapshot_integration(self):
        db,c=self.db();r=E.analyze_sqlite(db,self.dest);self.assertEqual(r['snapshot_commit']['estado'],'derivado_validado',r.get('errores'));self.assertTrue((self.dest/'snapshot_commit.db').is_file())
    def test_bitmap_count(self):
        from test_v12 import put
        raw=bytearray(64*1024);b=memoryview(raw)[1024:2048]
        for o,n in [(0,32),(4,64),(12,59),(16,30),(20,1),(24,0),(32,64),(40,32),(76,1),(96,0x40)]:put(b,o,n)
        put(b,56,0xef53,2);put(b,88,128,2);g=memoryview(raw)[2048:2080];put(g,0,3);put(g,4,4);put(g,8,5);put(g,12,59,2);put(g,14,30,2)
        raw[3072]=15;raw[4096]=3
        d=fs_metadata.ext_details(io.BytesIO(raw),0,len(raw))['grupos_muestra'][0];self.assertTrue(d['lectura_bitmap_bloques']['coincide_declarado']);self.assertTrue(d['lectura_bitmap_inodos']['coincide_declarado'])
        put(g,18,1,2);d=fs_metadata.ext_details(io.BytesIO(raw),0,len(raw))['grupos_muestra'][0];self.assertEqual(d['lectura_bitmap_inodos']['estado'],'omitido')
    def test_module_import_fail(self):
        with patch('dependencies.importlib.import_module',side_effect=OSError('DLL missing')):self.assertEqual(dependencies.locate('pyewf'), '')
    def test_module_wrong_api(self):
        with patch('dependencies.importlib.import_module',return_value=object()):self.assertEqual(dependencies.locate('pyewf'), '')
    def test_packaged_module(self):self.assertIn('sqlite_snapshot.py',setup_core.FILES)
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg unavailable')
    def test_transcode_real(self):
        root=self.p/'src';root.mkdir();src=root/'test.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x96:rate=10:duration=1','-c:v','mpeg4','-threads','1',str(src)],check=True);h=E.sha256(src)
        case,r=video_lab.derive(root,src.name,self.dest,{},'transcode');self.assertEqual(r['estado'],'derivado_decodificable_integridad_origen_verificada',r);self.assertTrue(r['recodificado']);self.assertEqual(E.sha256(src),h)
