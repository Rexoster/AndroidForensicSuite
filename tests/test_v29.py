import json, tempfile, threading, unittest, sqlite3, struct, csv
from pathlib import Path
from unittest.mock import patch
import profiles as P, engine as E, sparse
from test_engine import png, zipped

class Profiles(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.out=self.root/'out'
    def runp(self,profile,kind,source,**kw):
        c=P.run(profile,kind,source,self.out,authorized=True,log=lambda _:None,**kw);return c,json.loads((c/'perfil.json').read_text())
    def test_consent(self):
        with self.assertRaises(PermissionError): P.run('photos','raw','none',self.out)
        self.assertFalse(self.out.exists())
    def test_photos_filter_before_limit(self):
        p=self.root/'x.raw';p.write_bytes(zipped()*5+png());h=E.sha256(p);c,r=self.runp('photos','raw',p,hits=1);self.assertEqual(r['estado'],'completo');self.assertEqual(len(r['archivos']),1);self.assertEqual((c/r['archivos'][0]['archivo']).read_bytes(),png());self.assertEqual(E.sha256(p),h)
    def test_documents_filter(self):
        p=self.root/'x.raw';p.write_bytes(png()+zipped());c,r=self.runp('documents','raw',p);self.assertEqual([x['categoria'] for x in r['archivos']],['zip'])
    def test_folder_categories(self):
        src=self.root/'folder';src.mkdir();(src/'no_extension').write_bytes(png());(src/'movie.mp4').write_bytes(b'example');(src/'doc.txt').write_bytes(b'hello');c,r=self.runp('photos','folder',src);self.assertEqual(len(r['archivos']),1);self.assertEqual((c/r['archivos'][0]['archivo']).read_bytes(),png());self.assertEqual(r['archivos'][0]['procedencia'],'archivo_existente_firma')
        _,r=self.runp('media','folder',src);self.assertEqual({x['categoria'] for x in r['archivos']},{'imagen','video'})
    def test_acquisition_no_analysis(self):
        src=self.root/'folder';src.mkdir();(src/'sub').mkdir();(src/'sub'/'a.bin').write_bytes(b'example');c,r=self.runp('acquire','folder',src);self.assertEqual(r['estado'],'completo');self.assertFalse(r['etapas']);self.assertEqual((c/'evidencia/sub/a.bin').read_bytes(),b'example');self.assertTrue((c/'IMPORTAR_EN_AUTOPSY.txt').is_file());self.assertEqual(r['archivos'][0]['sha256'],E.sha256(src/'sub/a.bin'))
    def test_raw_acquisition(self):
        p=self.root/'x.raw';p.write_bytes(png());c,r=self.runp('acquire','raw',p);self.assertEqual((c/'evidencia/x.raw').read_bytes(),p.read_bytes());self.assertEqual(r['estado'],'completo');self.assertFalse(list(c.rglob('hallazgos.csv')))
    def test_split_acquisition_and_carve(self):
        a=self.root/'a.001';b=self.root/'a.002';a.write_bytes(png()[:12]);b.write_bytes(png()[12:]);c,r=self.runp('acquire','split',[a,b]);self.assertEqual((c/'evidencia/imagen.raw').read_bytes(),png());self.assertEqual(len(r['partes']),2);c,r=self.runp('photos','split',[a,b]);self.assertEqual(len(r['archivos']),1)
    def test_ewf_copy_and_gap(self):
        a=self.root/'x.E01';b=self.root/'x.E02';a.write_bytes(b'a');b.write_bytes(b'b');c,r=self.runp('acquire','ewf',a);self.assertEqual(r['estado'],'completo');self.assertEqual(len(r['archivos']),2);b.rename(self.root/'x.E03');_,r=self.runp('acquire','ewf',a);self.assertEqual(r['estado'],'error')
    def test_sparse(self):
        data=png();data+=b'\0'*((-len(data))%4);p=self.root/'x.img';p.write_bytes(struct.pack('<I4H4I',sparse.MAGIC,1,0,28,12,4,len(data)//4,1,0)+struct.pack('<2H2I',0xcac1,0,len(data)//4,12+len(data))+data);c,r=self.runp('photos','sparse',p);self.assertEqual(r['estado'],'completo');self.assertEqual(len(r['archivos']),1);c,r=self.runp('acquire','sparse',p);self.assertTrue((c/r['importar_autopsy']).is_file())
    def test_sqlite_profile(self):
        src=self.root/'folder';src.mkdir();p=src/'base';con=sqlite3.connect(p);con.execute('create table t(v)');con.execute('insert into t values(1)');con.commit();con.close();h=E.sha256(p)
        c,r=self.runp('sqlite','folder',src,config={});self.assertEqual(len(r['archivos']),1);self.assertTrue(list(c.rglob('laboratorio_sqlite.json')));self.assertEqual(E.sha256(p),h)
    def test_usb_scope_partial(self):
        dev={'serial':'test','state':'device','transport_id':'7'}
        def pull(exe,device,folder,log,cancel): (folder/'x.png').write_bytes(png());return 1
        with patch('automatic.resolve_adb',return_value='adb'),patch('automatic.discover',return_value=[dev]),patch('automatic.run_pull',side_effect=pull):
            c,r=self.runp('photos','usb',None,device=dev);self.assertEqual(r['estado'],'parcial');self.assertEqual(len(r['archivos']),1);self.assertTrue((c/'evidencia/x.png').is_file());self.assertTrue(list(c.rglob('inventario.csv')))
    def test_usb_changed_transport(self):
        dev={'serial':'test','state':'device','transport_id':'7'}
        with patch('automatic.resolve_adb',return_value='adb'),patch('automatic.discover',return_value=[dict(dev,transport_id='8')]),patch('automatic.run_pull') as pull:
            with self.assertRaises(ValueError): self.runp('acquire','usb',None,device=dev)
            pull.assert_not_called()
    def test_no_recursive_output(self):
        src=self.root/'folder';src.mkdir()
        with self.assertRaises(ValueError): P.run('photos','folder',src,src/'out',authorized=True)
    def test_copy_no_overwrite(self):
        a=self.root/'a';b=self.root/'b';a.write_bytes(b'a');b.write_bytes(b'b')
        with self.assertRaises(FileExistsError):P.copy_checked(a,b)
        self.assertEqual(b.read_bytes(),b'b')
    def test_cancel(self):
        a=self.root/'a';a.write_bytes(png());event=threading.Event();event.set()
        with self.assertRaises(E.Cancelled): self.runp('photos','raw',a,cancel=event)
    def test_audio_video_signature_filter(self):
        import wave
        p=self.root/'sound.wav'
        with wave.open(str(p),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0\0'*80)
        src=self.root/'x.raw';src.write_bytes(png()+p.read_bytes());_,r=self.runp('audio','raw',src);self.assertEqual([x['categoria'] for x in r['archivos']],['wav']);_,r=self.runp('videos','raw',src);self.assertFalse(r['archivos'])
