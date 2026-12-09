"""Reconstruct the last checksum-valid committed state of a local SQLite/WAL pair.
No original is written. The WAL association remains an assumption, not proof.
Format: https://sqlite.org/fileformat.html
"""
import hashlib, os, shutil, sqlite3
from pathlib import Path
import engine as E
import sqlite_history as H

CAP=512*1024**2

def reconstruct(db,dest,cancel=None,max_bytes=CAP,max_frames=100000):
    db=Path(db).resolve(strict=True); dest=Path(dest).resolve(); E.separate(db,dest)
    wal=Path(str(db)+'-wal')
    if not wal.is_file() or wal.is_symlink(): return {'estado':'sin_wal'}
    E.separate(wal,dest)
    dest.mkdir(parents=True,exist_ok=True)
    part=dest/'snapshot_commit.db.part'; final=dest/'snapshot_commit.db'
    if part.exists() or final.exists(): raise FileExistsError('El destino de snapshot ya existe.')
    created=False
    def check(): E.check(cancel)
    before={str(p):E.sha256(p,cancel) for p in (db,wal)}
    try:
        with db.open('rb') as f,wal.open('rb') as w:
            header=f.read(100)
            if len(header)!=100 or header[:16]!=b'SQLite format 3\x00': raise ValueError('SQLite inválido.')
            page=int.from_bytes(header[16:18],'big'); page=65536 if page==1 else page
            if page<512 or page>65536 or page&(page-1): raise ValueError('Página SQLite inválida.')
            base_size=db.stat().st_size
            if base_size%page: raise ValueError('DB base truncada.')
            info,frames=H.wal_index(w,page,check,max_frames)
            last=info['ultimo_commit']
            if not last:return {'estado':'sin_commit_valido','wal':info}
            n=frames[last-1][2]; size=n*page
            if not size or size>max_bytes or size>shutil.disk_usage(dest).free: raise ValueError('Snapshot supera límite o espacio libre.')
            latest={}
            for offset,num,_ in frames[:last]:
                if num<=n:latest[num]=offset+24
            if n>base_size//page and any(i not in latest for i in range(base_size//page+1,n+1)):
                raise ValueError('Faltan páginas para reconstruir el snapshot.')
            # Use contiguous batches for unmodified ranges, avoiding page-size reads on large DBs.
            with part.open('xb') as out:
                created=True
                i=1
                while i<=n:
                    check()
                    if i in latest:
                        w.seek(latest[i]); data=w.read(page); count=1
                    else:
                        count=1
                        while count<max(1,E.MIB//page) and i+count<=n and i+count not in latest:count+=1
                        f.seek((i-1)*page); data=f.read(page*count)
                    if len(data)!=page*count:raise IOError('Página incompleta.')
                    out.write(data);i+=count
        # immutable mode avoids sidecars and replay; snapshot already contains WAL pages.
        con=sqlite3.connect(part.as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            con.execute('PRAGMA query_only=ON'); con.execute('PRAGMA trusted_schema=OFF')
            con.set_progress_handler(lambda:int(bool(cancel and cancel.is_set())),10000)
            integrity=con.execute('PRAGMA integrity_check(1)').fetchone()[0]
        finally:con.close()
        check()
        if integrity!='ok':raise ValueError('Snapshot no supera integrity_check: '+str(integrity))
        after={str(p):E.sha256(p,cancel) for p in (db,wal)}
        if before!=after:raise IOError('Los originales cambiaron.')
        digest=E.sha256(part,cancel);part.rename(final);created=False
        return {'estado':'derivado_validado','archivo':final.name,'bytes':size,'sha256':digest,'sha256_origen':before,'commit_frame':last,'wal':info,'integrity_check':integrity,'nota':'Estado del último commit válido del prefijo examinado; asociación DB/WAL no demostrada. No equivale a recuperación de registros eliminados.'}
    finally:
        if created:part.unlink(missing_ok=True)
