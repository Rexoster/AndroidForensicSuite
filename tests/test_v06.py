import hashlib, json, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
import engine, ewf, pipeline, evidence

class Backend:
    def __init__(self, paths, data, declared=None): self.paths=paths; self.data=data; self.declared=declared; self.closed=False
    def glob(self, source): return list(map(str,self.paths))
    def handle(self): return self
    def open(self, paths): self.pos=0
    def close(self): self.closed=True
    def get_media_size(self): return len(self.data) if self.declared is None else self.declared
    def read_buffer(self, n): b=self.data[self.pos:self.pos+n]; self.pos+=len(b); return b

class NewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=Path(self.tmp.name); self.out=self.base/'out'; self.e01=self.base/'test.E01'; self.e01.write_bytes(b'container1'); self.e02=self.base/'test.E02'; self.e02.write_bytes(b'container2')
    def state(self, case): return json.loads((case/'caso.json').read_text())
    def test_ewf_export(self):
        data=b'a'*1024; b=Backend([self.e01,self.e02],data); case=ewf.export(self.e01,self.out,lambda _:None,backend=b)
        self.assertTrue(b.closed); self.assertEqual((case/'imagen.raw').read_bytes(),data); self.assertEqual(self.state(case)['sha256_salida'],hashlib.sha256(data).hexdigest()); self.assertEqual(self.e01.read_bytes(),b'container1'); self.assertEqual(self.e02.read_bytes(),b'container2')
    def test_ewf_truncated(self):
        b=Backend([self.e01],b'x',20)
        with self.assertRaises(RuntimeError): ewf.export(self.e01,self.out,backend=b)
        self.assertTrue(b.closed); self.assertFalse(list(self.out.rglob('*.raw*'))); self.assertEqual(self.state(next(self.out.iterdir()))['estado'],'error')
    def test_ewf_capacity(self):
        with self.assertRaises(RuntimeError): ewf.export(self.e01,self.out,max_bytes=2,backend=Backend([self.e01],b'123'))
        self.assertFalse(list(self.out.rglob('*.raw*')))
    def test_ewf_cancel(self):
        event=threading.Event(); event.set(); case=ewf.export(self.e01,self.out,cancel=event,backend=Backend([self.e01],b'x')); self.assertEqual(self.state(case)['estado'],'cancelado'); self.assertFalse(list(case.glob('*.raw*')))
    def test_ewf_changed(self):
        b=Backend([self.e01],b'x'); old=b.close
        def change(): old(); self.e01.write_bytes(b'changed')
        b.close=change
        with self.assertRaises(RuntimeError): ewf.export(self.e01,self.out,backend=b)
        self.assertFalse(list(self.out.rglob('*.raw*')))
    def test_ewf_duplicate(self):
        with self.assertRaises(ValueError): ewf.export(self.e01,self.out,backend=Backend([self.e01,self.e01],b'x'))
    def test_pipeline_raw(self):
        src=self.base/'x.raw'; src.write_bytes(b'\0'*2048+b'%PDF-1.4\n%%EOF\n'+b'\0'*2048)
        case=pipeline.run(src,self.out,lambda _:None,authorized=True); report=json.loads((case/'flujo.json').read_text()); self.assertEqual(self.state(case)['estado'],'completo'); self.assertEqual(len(report['pasos']),3); self.assertTrue(list(case.rglob('catalogo.sqlite')))
    def test_pipeline_folder_and_optional_failure(self):
        src=self.base/'folder'; src.mkdir(); (src/'a.txt').write_text('sample')
        with patch('advanced.run_external',side_effect=FileNotFoundError('motor')):
            case=pipeline.run(src,self.out,lambda _:None,tools={'exiftool':'absent'},authorized=True)
        self.assertEqual(self.state(case)['estado'],'completo_con_errores'); self.assertEqual(len(json.loads((case/'flujo.json').read_text())['pasos']),3); self.assertEqual((src/'a.txt').read_text(),'sample')
    def test_pipeline_permission(self):
        with self.assertRaises(PermissionError): pipeline.run(self.e01,self.out)
    def test_pipeline_cancel(self):
        event=threading.Event(); src=self.base/'f'; src.mkdir()
        def cancel(*a): event.set(); c=engine.new_case(a[1],'test',src); engine.end_case(c,'cancelado'); return c
        with patch('engine.inventory',side_effect=cancel): case=pipeline.run(src,self.out,lambda _:None,event,authorized=True)
        self.assertEqual(self.state(case)['estado'],'cancelado')
    def test_evidence_preview(self):
        src=self.base/'case'; src.mkdir(); (src/'r.json').write_text('abcdef'); (src/'a.jpg').write_bytes(b'fake')
        rows=list(evidence.iter_files(src)); self.assertEqual(len(rows),2); self.assertEqual(evidence.preview(src,'r.json',3),('abc',True))
        with self.assertRaises(ValueError): evidence.preview(src,'a.jpg')
        with self.assertRaises(ValueError): evidence.local_file(src,'../test.E01')
    def test_evidence_symlink(self):
        src=self.base/'case'; src.mkdir()
        try: (src/'link.txt').symlink_to(self.e01)
        except OSError: self.skipTest('symlink not permitted')
        self.assertEqual(list(evidence.iter_files(src)),[])
        with self.assertRaises(ValueError): evidence.local_file(src,'link.txt')

if __name__=='__main__': unittest.main()
