import unittest, tempfile, hashlib, json, csv, threading, os
from pathlib import Path
from unittest.mock import patch
import engine as E, images, case_verify as V, setup_core
from test_engine import png

class V19(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def parts(self):
        a=self.root/'a';b=self.root/'b';a.write_bytes(b'abc');b.write_bytes(b'defgh');return images.SplitImage([a,b])
    def case(self):
        src=self.root/'image.raw';src.write_bytes(b'xx'+png()+b'end');return E.carve_image(src,self.root/'out',log=lambda _:None)
    def test_combined_hash(self):
        s=self.parts();progress=[];h,manifest=s.hash_manifest(E.check,progress=lambda a,b:progress.append((a,b)),chunk_size=2)
        self.assertEqual(h,hashlib.sha256(b'abcdefgh').hexdigest());self.assertEqual(manifest,s.manifest(E.sha256,None));self.assertEqual(progress[-1],(8,8))
    def test_one_open_each(self):
        s=self.parts();original=Path.open;calls=[]
        def tracked(p,*args,**kwargs):calls.append(p);return original(p,*args,**kwargs)
        with patch.object(Path,'open',tracked):s.hash_manifest(E.check)
        self.assertEqual(calls,list(s.parts))
    def test_cancel(self):
        s=self.parts();event=threading.Event();event.set()
        with self.assertRaises(E.Cancelled):s.hash_manifest(E.check,event)
    def test_modified_during_read(self):
        s=self.parts()
        def change(a,b):
            if a==2:s.parts[0].write_bytes(b'xyz1')
        with self.assertRaises(OSError):s.hash_manifest(E.check,progress=change,chunk_size=2)
    def test_integrated_split(self):
        s=self.parts()
        with patch.object(images.SplitImage,'manifest',side_effect=AssertionError('old extra pass')):
            case=E.carve_image(s,self.root/'out',log=lambda _:None)
        self.assertTrue(json.loads((case/'caso.json').read_text())['origen_sin_cambios'])
    def test_verified(self):
        c=self.case();rows=[];r=V.inspect(c,rows.append);self.assertTrue(r['coincidencia']);self.assertEqual(r['conteos']['verificado'],1)
        self.assertEqual(rows[0]['sha256_esperado'],rows[0]['sha256_actual'])
    def test_modified(self):
        c=self.case();p=next((c/'recuperados').iterdir());p.write_bytes(b'X'*p.stat().st_size)
        self.assertEqual(V.inspect(c,lambda _:None)['conteos']['modificado'],1)
    def test_missing_extra(self):
        c=self.case();next((c/'recuperados').iterdir()).unlink();(c/'recuperados'/'extra.txt').write_text('test')
        counts=V.inspect(c,lambda _:None)['conteos'];self.assertEqual((counts['faltante'],counts['sin_registro']),(1,1))
    def test_traversal(self):
        c=self.case();m=c/'hallazgos.csv'
        with m.open('a',encoding='utf-8') as f:f.write('0,0,txt,1,'+'a'*64+',test,../secret.txt\n')
        self.assertEqual(V.inspect(c,lambda _:None)['conteos']['invalido'],1)
    def test_report(self):
        c=self.case();h=E.sha256(c/'hallazgos.csv');out=V.run(c,self.root/'audit',log=lambda _:None);r=json.loads((out/'verificacion.json').read_text());self.assertEqual(r['estado'],'completo');self.assertEqual(r['sha256_informe'],E.sha256(out/'verificacion.csv'));self.assertEqual(E.sha256(c/'hallazgos.csv'),h)
    def test_nested_output_rejected(self):
        c=self.case()
        with self.assertRaises(ValueError):V.run(c,c/'nested')
    def test_installer(self):self.assertIn('case_verify.py',setup_core.FILES)
