import json, sqlite3, struct, tempfile, threading, unittest, shutil
from pathlib import Path
import engine as E
import sqlite_history as H

class V05(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.p=Path(self.tmp.name); self.db=self.p/'demo.db'; self.dest=self.p/'reports'
    def tearDown(self): self.tmp.cleanup()
    def rows(self): return [json.loads(x) for x in (self.dest/'registros_historicos.jsonl').read_text(encoding='utf-8').splitlines()]
    def create_wal(self):
        con=sqlite3.connect(self.db); con.execute('pragma journal_mode=wal'); con.execute('pragma wal_autocheckpoint=0'); con.execute('create table t(id integer primary key, value text)'); con.commit()
        con.execute('insert into t values(1,?)',('OLD_VALUE',)); con.commit(); con.execute('update t set value=? where id=1',('NEW_VALUE',)); con.commit()
        return con
    def test_real_wal_versions(self):
        con=self.create_wal()
        try:
            before=E.sha256(self.db),E.sha256(str(self.db)+'-wal'); info=H.analyze(self.db,self.dest); rows=self.rows(); self.assertTrue(info['wal']['cabecera_valida']); self.assertGreater(info['wal']['ultimo_commit'],0)
            self.assertTrue(any(r['fuente']=='wal_version_anterior' and 'OLD_VALUE' in r['valores'] for r in rows)); self.assertTrue(any(r['fuente']=='wal_ultimo_commit_pagina' and 'NEW_VALUE' in r['valores'] for r in rows)); self.assertTrue(all(not r['eliminacion_confirmada'] for r in rows)); self.assertEqual(before,(E.sha256(self.db),E.sha256(str(self.db)+'-wal')))
        finally: con.close()
    def test_bad_header(self):
        con=self.create_wal()
        try:
            wal=Path(str(self.db)+'-wal'); data=bytearray(wal.read_bytes()); data[24]^=1
            import io
            result,frames=H.wal_index(io.BytesIO(data),4096,lambda:None,100); self.assertFalse(result['cabecera_valida']); self.assertEqual(frames,[])
        finally: con.close()
    def test_bad_frame(self):
        con=self.create_wal()
        try:
            wal=Path(str(self.db)+'-wal'); data=bytearray(wal.read_bytes()); data[-1]^=1
            import io
            page=int.from_bytes(data[8:12],'big'); result,frames=H.wal_index(io.BytesIO(data),page,lambda:None,100); self.assertEqual(result['estado'],'checksum_invalido'); self.assertGreater(len(frames),0)
        finally: con.close()
    def test_truncated(self):
        con=self.create_wal()
        try:
            import io
            data=Path(str(self.db)+'-wal').read_bytes()[:-1]; r,frames=H.wal_index(io.BytesIO(data),int.from_bytes(data[8:12],'big'),lambda:None,100); self.assertEqual(r['estado'],'cola_truncada')
        finally: con.close()
    def test_uncommitted_and_big_endian(self):
        import io
        p=512; h=struct.pack('>6I',0x377f0683,3007000,p,0,5,6); ck=H.checksum(h,'>'); h+=struct.pack('>2I',*ck)
        for n,commit in [(2,2),(2,0)]:
            data=b'\0'*p; fh=struct.pack('>4I',n,commit,5,6); ck=H.checksum(data,'>',H.checksum(fh[:8],'>',ck)); h+=fh+struct.pack('>2I',*ck)+data
        r,frames=H.wal_index(io.BytesIO(h),p,lambda:None,100); self.assertEqual(r['ultimo_commit'],1); self.assertEqual(len(frames),2)
    def test_freelist_real(self):
        con=sqlite3.connect(self.db)
        try:
            con.execute('pragma page_size=512'); con.execute('pragma secure_delete=off'); con.execute('create table t(x)'); con.executemany('insert into t values(?)',[(f'ROW_{i:04d}_'+('x'*100),) for i in range(300)]); con.commit(); con.execute('drop table t'); con.commit()
        finally: con.close()
        h=E.sha256(self.db); r=H.analyze(self.db,self.dest); self.assertGreater(r['freelist_paginas'],0); self.assertTrue(any(x['fuente']=='freelist_candidato' and any(isinstance(v,str) and v.startswith('ROW_') for v in x['valores']) for x in self.rows())); self.assertEqual(h,E.sha256(self.db))
    def test_record_types(self):
        # 5 columns: null, -2, text, blob, integer constant 1
        data=bytes([6,0,1,15,14,9,254])+b'A'+b'B'; self.assertEqual(H.record(data,'utf-8'),[None,-2,'A',{'blob_bytes':1,'hex_prefijo':'42','truncado':False},1])
    def test_invalid_record(self):
        for data in (b'\x02\x0a',b'\x02\x01',b'\x02\x0f\xff',b'\x80'):
            with self.assertRaises(ValueError): H.record(data,'utf-8')
    def test_limits(self):
        con=self.create_wal()
        try:
            r=H.analyze(self.db,self.dest,max_pages=1,max_records=1); self.assertEqual(r['wal']['estado'],'limite_frames'); self.assertLessEqual(len(self.rows()),1)
        finally: con.close()
    def test_inventory_integration(self):
        con=self.create_wal()
        try:
            report=E.analyze_sqlite(self.db,self.dest); self.assertIn('historial_estructurado',report); self.assertTrue((self.dest/'wal_frames.jsonl').exists())
        finally: con.close()
    def test_cancellation(self):
        con=self.create_wal(); event=threading.Event(); event.set()
        try:
            with self.assertRaises(E.Cancelled): H.analyze(self.db,self.dest,event)
        finally: con.close()
