from contextlib import closing
import json, tempfile, threading, unittest, struct, zlib, sqlite3
from pathlib import Path
from unittest.mock import patch
import automatic as A, engine as E, sparse

SILENT=lambda _:None
DEV={'serial':'test123','state':'device','model':'Demo Phone','product':'demo','transport_id':'5','usb':'1-2'}
class V04(unittest.TestCase):
    def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.p=Path(self.tmp.name); self.out=self.p/'out'
    def tearDown(self): self.tmp.cleanup()
    def data(self,p): return json.loads(p.read_text(encoding='utf-8'))
    def test_parse_devices(self):
        text='* daemon started\nList of devices attached\nabc device usb:1-1 product:foo model:Demo_Phone transport_id:5\ndef unauthorized transport_id:6\nghi offline\n'
        d=A.parse_devices(text); self.assertEqual([x['state'] for x in d],['device','unauthorized','offline']); self.assertEqual(d[0]['model'],'Demo Phone'); self.assertEqual(d[0]['transport_id'],'5')
    def test_empty_discovery(self): self.assertEqual(A.parse_devices('List of devices attached\n\n'),[])
    def test_selection(self):
        self.assertEqual(A.select_ready([DEV], 'test123'),DEV)
        for d,s in [([], 'test123'),([dict(DEV,state='offline')],'test123'),([dict(DEV,state='unauthorized')],'test123'),([DEV],'-s')]:
            with self.assertRaises(ValueError): A.select_ready(d,s)
    def test_no_consent(self):
        with patch('automatic.discover') as d:
            with self.assertRaises(PermissionError): A.automatic_case('adb','test123',self.out)
            d.assert_not_called(); self.assertFalse(self.out.exists())
    def test_changed_transport(self):
        with patch('automatic.resolve_adb',return_value='fake'), patch('automatic.discover',return_value=[DEV]), patch('automatic.run_pull') as pull:
            with self.assertRaises(ValueError): A.automatic_case('adb','test123',self.out,authorized=True,expected_transport='99')
            pull.assert_not_called()
    def execute(self,rc=0,stop=False):
        event=threading.Event()
        def pull(exe,d,folder,logfile,cancel):
            (folder/'photo.jpg').write_bytes(b'example'); (folder/'duplicate.jpg').write_bytes(b'example')
            with closing(sqlite3.connect(folder/'db.sqlite')) as db, db: db.execute('create table t(x)'); db.execute('insert into t values (123)')
            if stop: cancel.set(); E.check(cancel)
            return rc
        with patch('automatic.resolve_adb',return_value='fake'),patch('automatic.discover',return_value=[DEV]),patch('automatic.run_pull',side_effect=pull):
            return A.automatic_case('adb','test123',self.out,SILENT,event,True,'5')
    def test_pipeline(self):
        c=self.execute(); info=self.data(c/'caso.json'); self.assertEqual(info['estado'],'completo'); self.assertEqual(info['archivos'],3); self.assertEqual(info['bases_sqlite'],1)
        steps=self.data(c/'asistente.json')['pasos']; self.assertEqual(steps['catalogo']['estado'],'completo'); self.assertTrue((c/steps['catalogo']['subcaso']/'duplicados.csv').is_file()); self.assertEqual((c/'copia/photo.jpg').read_bytes(),b'example')
    def test_partial_pipeline(self):
        c=self.execute(1); self.assertTrue(self.data(c/'caso.json')['adquisicion_parcial']); self.assertEqual(self.data(c/'asistente.json')['pasos']['adquisicion']['estado'],'parcial'); self.assertEqual(self.data(c/'caso.json')['estado'],'completo_con_errores')
    def test_cancel_pipeline(self):
        c=self.execute(stop=True); self.assertEqual(self.data(c/'caso.json')['estado'],'cancelado'); self.assertTrue((c/'copia/photo.jpg').is_file()); self.assertNotIn('inventario',self.data(c/'asistente.json')['pasos'])
    def test_pull_arguments(self):
        with patch('automatic.subprocess.Popen') as popen:
            p=popen.return_value; p.poll.return_value=0; p.returncode=0
            A.run_pull('adb',DEV,self.p,self.p/'log',None)
            self.assertEqual(popen.call_args.args[0],['adb','-t','5','pull','-a','/sdcard/.',str(self.p)])
    def sparsefile(self,bad=False):
        data=b'ABCD'+b'xyzz'+b'\0'*4; crc=zlib.crc32(data)
        def chunk(k,n,p): return struct.pack('<HHII',k,0,n,12+len(p))+p
        b=struct.pack('<I4H4I',sparse.MAGIC,1,0,28,12,4,3,4,crc)+chunk(0xcac1,1,b'ABCD')+chunk(0xcac2,1,b'xyzz')+chunk(0xcac3,1,b'')+chunk(0xcac4,0,struct.pack('<I',crc^int(bad)))
        p=self.p/'test.sparse'; p.write_bytes(b); return p,data
    def test_sparse(self):
        p,data=self.sparsefile(); before=E.sha256(p); c=sparse.expand(p,self.out,SILENT); self.assertEqual((c/'expandida.raw').read_bytes(),data); self.assertEqual(E.sha256(p),before); self.assertEqual(self.data(c/'sparse.json')['rangos_desconocidos'][0]['offset'],8)
    def test_sparse_bad_crc(self):
        p,_=self.sparsefile(True)
        with self.assertRaises(ValueError): sparse.expand(p,self.out,SILENT)
        self.assertFalse(list(self.out.rglob('*.raw*')))
    def test_sparse_limit(self):
        p,_=self.sparsefile()
        with self.assertRaises(ValueError): sparse.expand(p,self.out,SILENT,max_bytes=4)
    def test_sparse_truncated(self):
        p,_=self.sparsefile(); p.write_bytes(p.read_bytes()[:-1]);
        with self.assertRaises(ValueError): sparse.expand(p,self.out,SILENT)
    def test_sparse_cancel(self):
        p,_=self.sparsefile(); e=threading.Event(); e.set(); c=sparse.expand(p,self.out,SILENT,e); self.assertEqual(self.data(c/'caso.json')['estado'],'cancelado')
