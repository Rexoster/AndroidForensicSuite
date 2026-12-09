import unittest,tempfile,json,threading
from pathlib import Path
from test_engine import png,zipped
import projects as P, profiles,engine as E,setup_core

class Projects(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=P.Project.create(self.root,'Prueba de proyecto','Descripción');self.addCleanup(self.p.close)
    def run_profile(self,key='photos',kind='raw',source=None):
        if source is None:source=self.root/'test.raw';source.write_bytes(png()+zipped())
        rid,out=self.p.begin('profiles',key,source,{'kind':kind});self.p.log(rid,'Escaneando');case=profiles.run(key,kind,source,out,authorized=True,review=True,log=lambda _:None);self.p.finish(rid,case);return rid,case
    def test_named_format(self):
        self.assertEqual(self.p.file.suffix,'.afsproj');self.assertEqual(self.p.info['name'],'Prueba de proyecto');self.assertTrue(self.p.db.is_file())
    def test_same_name_refused(self):
        with self.assertRaises(FileExistsError):P.Project.create(self.root,'Prueba de proyecto')
    def test_windows_reserved(self):
        for n in ('CON','LPT1','..','NUL.txt'):
            with self.assertRaises(ValueError):P.safe_name(n)
    def test_exclusive_session(self):
        with self.assertRaises(ValueError):P.Project(self.p.file)
    def test_catalog_no_export_before_selection(self):
        rid,case=self.run_profile();r=self.p.list_items();self.assertEqual(len(r),1);self.assertEqual(r[0]['category'],'imagen');self.assertEqual(self.p.path(r[0]['id']).read_bytes(),png());self.assertEqual(list((self.p.root/'Exportaciones').iterdir()),[]);self.assertEqual(self.p.runs()[0]['state'],'completo')
    def test_selective_export(self):
        self.run_profile('all');r=self.p.list_items('imagen')[0];dest=self.root/'select';file=self.p.export(r['id'],dest);self.assertEqual(file.parent.name,'Fotografias');self.assertEqual(file.read_bytes(),png());self.assertEqual(self.p.item(r['id'])['export_count'],1);self.assertEqual(len(list(dest.rglob('*.*'))),1)
        with self.assertRaises(FileExistsError):self.p.export(r['id'],dest)
    def test_reopen(self):
        self.run_profile();descriptor=self.p.file;self.p.close();other=P.Project(descriptor);self.addCleanup(other.close);self.assertEqual(len(other.list_items()),1);self.assertEqual(other.runs()[0]['state'],'completo')
    def test_interrupted(self):
        rid,out=self.p.begin('profiles','photos','x',{'kind':'raw'});self.p.log(rid,'Bloque 42');self.p.close();other=P.Project(self.p.file);self.addCleanup(other.close);r=other.runs()[0];self.assertEqual(r['state'],'interrumpido');self.assertEqual(r['last_event'],'Bloque 42');self.assertTrue(out.is_dir())
    def test_tampered_refused(self):
        self.run_profile();r=self.p.list_items()[0];p=self.p.path(r['id']);p.write_bytes(b'x'*r['size']);
        with self.assertRaises(ValueError):self.p.export(r['id'])
        self.assertFalse(list((self.p.root/'Exportaciones').iterdir()))
    def test_export_into_workspace_refused(self):
        self.run_profile();r=self.p.list_items()[0]
        with self.assertRaises(ValueError):self.p.export(r['id'],self.p.work)
    def test_export_into_source_refused(self):
        folder=self.root/'original';folder.mkdir();(folder/'x.png').write_bytes(png());self.run_profile('photos','folder',folder);r=self.p.list_items()[0]
        with self.assertRaises(ValueError):self.p.export(r['id'],folder/'another')
        self.assertEqual(len(list(folder.iterdir())),1)
    def test_all_folder_catalog(self):
        folder=self.root/'original';folder.mkdir();(folder/'x.png').write_bytes(png());(folder/'note.txt').write_text('test');self.run_profile('all','folder',folder);self.assertEqual({r['category'] for r in self.p.list_items()},{'imagen','documento'})
    def test_failed_state(self):
        rid,out=self.p.begin('raw',None,'source');self.p.fail(rid,OSError('sin espacio'));r=self.p.runs()[0];self.assertEqual(r['state'],'error');self.assertEqual(r['error'],'sin espacio')
    def test_error_case_blocks_export(self):
        rid,case=self.run_profile();E.end_case(case,'origen_modificado');rid2,out=self.p.begin('raw',None,'source');import shutil;dest=out/'case';shutil.copytree(case,dest);self.p.finish(rid2,dest);r=[x for x in self.p.list_items() if x['run_id']==rid2][0];self.assertFalse(r['exportable']);
        with self.assertRaises(ValueError):self.p.export(r['id'])
    def test_filter_literal_percent(self):
        self.run_profile();self.assertFalse(self.p.list_items(query='%'));self.assertEqual(len(self.p.list_items('imagen')),1);self.assertFalse(self.p.list_items('video'))
    def test_copy_project_folder(self):
        self.run_profile();self.p.close();import shutil;dest=self.root/'moved';shutil.copytree(self.p.root,dest);q=P.Project(dest/self.p.file.name);self.addCleanup(q.close);self.assertEqual(q.path(q.list_items()[0]['id']).read_bytes(),png())
    def test_packaging(self):
        self.assertIn('projects.py',setup_core.FILES);self.assertIn('project_ui.py',setup_core.FILES)
    def test_export_acquisition_preserves_tree(self):
        folder=self.root/'original';folder.mkdir();(folder/'DCIM').mkdir();(folder/'DCIM'/'x.png').write_bytes(png());rid,_=self.run_profile('acquire','folder',folder);out=self.p.export_acquisition(rid);self.assertEqual((out/'evidencia'/'DCIM'/'x.png').read_bytes(),png());self.assertTrue((out/'IMPORTAR_EN_AUTOPSY.txt').is_file());self.assertEqual(self.p.list_items()[0]['export_count'],1)
    def test_acquisition_ewf_keeps_segment_names(self):
        a=self.root/'x.E01';a.write_bytes(b'test');(self.root/'x.E02').write_bytes(b'data');rid,_=self.run_profile('acquire','ewf',a);out=self.p.export_acquisition(rid);self.assertEqual({x.name for x in (out/'evidencia').iterdir()},{'x.E01','x.E02'})
    def test_preview_and_extension_persist(self):
        self.run_profile();r=self.p.list_items(extension='png')[0];self.assertFalse(self.p.list_items(extension='jpg'));self.p.reviewed(r['id'],'previsualizado');self.p.close();q=P.Project(self.p.file);self.addCleanup(q.close);self.assertEqual(q.item(r['id'])['preview_state'],'previsualizado')
    def test_persistent_event_history(self):
        rid,_=self.p.begin('profiles','photos','origin');self.p.log(rid,'Primero');self.p.log(rid,'Segundo');self.assertEqual([x['message'] for x in self.p.events(rid)],['Segundo','Primero'])
