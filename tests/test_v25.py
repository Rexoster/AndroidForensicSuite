import json, sqlite3, tempfile, unittest, shutil, threading
from pathlib import Path
from unittest.mock import patch
import sqlite_lab as L, install_all as I, dependencies as D, engine as E, setup_core as C

class V25(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    def db(self):
        p=self.root/'fixture.db'
        con=sqlite3.connect(p);con.execute('create table fixture(id integer primary key, value text)');con.execute('insert into fixture values(1,?)',('sample',));con.commit();con.close();return p
    def test_lab_real_sqlite(self):
        p=self.db(); h=E.sha256(p)
        with patch('dependencies.locate',return_value=''): case=L.run(p,self.root/'out',log=lambda _:None)
        r=json.loads((case/'laboratorio_sqlite.json').read_text());self.assertTrue(r['original_intacto']);self.assertEqual(r['backup']['estado'],'validado');self.assertEqual(r['recover']['estado'],'omitido');self.assertEqual(E.sha256(p),h)
        con=sqlite3.connect(case/'base_validada.db');self.assertEqual(con.execute('select value from fixture').fetchone(),('sample',));con.close()
    def test_wal_copy_and_validation(self):
        p=self.db(); con=sqlite3.connect(p);con.execute('pragma journal_mode=wal');con.execute('pragma wal_autocheckpoint=0');con.execute("update fixture set value='updated'");con.commit()
        try:
            wal=Path(str(p)+'-wal');before=E.sha256(wal)
            with patch('dependencies.locate',return_value=''): case=L.run(p,self.root/'out',log=lambda _:None)
            self.assertEqual(E.sha256(wal),before)
            c=sqlite3.connect(case/'base_validada.db');self.assertEqual(c.execute('select value from fixture').fetchone(),('updated',));c.close()
        finally:con.close()
    def test_copy_cap(self):
        p=self.db()
        with self.assertRaises(ValueError):L.copy_inputs(p,self.root,max_bytes=1)
    def test_symlink(self):
        p=self.db(); link=self.root/'link.db';link.symlink_to(p)
        with self.assertRaises(ValueError):L.run(link,self.root/'out')
    def test_cancel(self):
        p=self.db(); ev=threading.Event();ev.set();case=L.run(p,self.root/'out',cancel=ev)
        self.assertEqual(json.loads((case/'caso.json').read_text())['estado'],'cancelado')
    def test_no_sql_execution(self):
        p=self.db();out=self.root/'out';out.mkdir()
        class Fake:
            returncode=0
            def __init__(self,args,**kw): self.args=args;kw['stdout'].write(b'CREATE TABLE fixture(x);');self.assertions=kw
            def poll(self):return 0
        with patch('sqlite_lab.subprocess.Popen',Fake):r=L.export_recover(p,out,'sqlite3')
        self.assertEqual(r['estado'],'sql_candidato');self.assertEqual((out/'recuperacion.sql').read_bytes(),b'CREATE TABLE fixture(x);');self.assertEqual(list(out.glob('*.db')),[])
    def test_installer_preserves_existing(self):
        before={'adb':{'ruta':'existing','estado':'verificado'},'sqlitecli':{'ruta':'','estado':'no_localizado'}}
        after={'adb':before['adb'],'sqlitecli':{'ruta':'new','estado':'verificado'}}
        with patch('dependency_health.scan',side_effect=[before,after]),patch('dependencies.locate',side_effect=lambda k,*_: 'existing' if k=='adb' else ''),patch('dependencies.ensure',return_value={'estado':'localizado','ruta':'new'}) as ensure,patch('setup_core.refresh_path'):
            cfg,r=I.execute(['adb','sqlitecli'],{},self.root,log=lambda _:None)
        self.assertEqual(r['estado'],'verificado');self.assertEqual(r['intentos']['adb']['estado'],'conservado');self.assertEqual(cfg['sqlitecli'],'new');ensure.assert_called_once()
    def test_installer_failure_continues(self):
        status={k:{'ruta':'','estado':'no_localizado'} for k in ('java','fqlite','adb')}
        with patch('dependency_health.scan',return_value=status),patch('dependencies.locate',return_value=''),patch('dependencies.ensure',side_effect=RuntimeError('failed')),patch('setup_core.refresh_path'):
            _,r=I.execute(['fqlite','adb'],{},self.root,log=lambda _:None)
        self.assertEqual(r['intentos']['fqlite']['estado'],'bloqueado');self.assertEqual(r['intentos']['adb']['estado'],'error');self.assertEqual(r['estado'],'requiere_revision')
    def test_packaging(self):
        self.assertIn('sqlite_lab.py',C.FILES);self.assertIn('install_all.py',C.FILES);self.assertEqual(C.PACKAGES['sqlitecli'][0],'SQLite.SQLite')
    @unittest.skipUnless(shutil.which('sqlite3'),'SQLite CLI no disponible')
    def test_real_recover_cli(self):
        import fixture_checks
        self.assertIn('100/100',fixture_checks.sqlite_recover_test(self.root,shutil.which('sqlite3')))
