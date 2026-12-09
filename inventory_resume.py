"""Durable batches for local EXT4/F2FS metadata inventories (not content recovery)."""
import csv, json, sqlite3, os, uuid
from contextlib import closing
from pathlib import Path
import engine as E, projects as P, ext_scan as X, f2fs_inventory as F
from ext_recovery import ExtVolume

BATCH=256

def run(source,output,kind,offset,start,limit,log=print,cancel=None,*,authorized=False,progress=lambda n,t:None):
    if not authorized:raise PermissionError('Se requiere autorización expresa.')
    if kind not in ('extscan','f2fsscan'):raise ValueError('Motor no compatible.')
    ext=kind=='extscan'
    if not (1 if ext else 0)<=start or not 1<=limit<=(X.MAX_SCAN if ext else F.MAX_BLOCKS):raise ValueError('Rango inválido.')
    p=P.no_links(source).resolve(strict=True)
    if not p.is_file():raise ValueError('Origen no regular.')
    E.separate(p,output);case=P.no_links(Path(output)/'inventory_checkpoint');case.mkdir(parents=True,exist_ok=True)
    db=P.no_links(case/'progreso.sqlite');meta=P.no_links(case/'caso.json');target=P.no_links(case/('candidatos_ext4.csv' if ext else 'tablas_f2fs.csv'))
    if not meta.exists():E.jsonwrite(meta,{'version':E.VERSION,'modo':kind+'_reanudable','origen':str(p),'inicio_utc':E.utc(),'estado':'en_proceso'})
    settings=json.dumps({'source':str(p),'size':p.stat().st_size,'kind':kind,'offset':offset,'start':start,'limit':limit},sort_keys=True)
    pos=start;status='error';err=None;initial=None
    with closing(sqlite3.connect(db)) as c:
        c.execute('PRAGMA synchronous=FULL');c.executescript('CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY CHECK(id=1),settings TEXT,digest TEXT,pos INTEGER,total INTEGER,omitted INTEGER);CREATE TABLE IF NOT EXISTS batches(start INTEGER PRIMARY KEY,stop INTEGER,report TEXT,rows TEXT);')
        try:
            initial=E.sha256(p,cancel);old=c.execute('SELECT settings,digest,pos,total,omitted FROM checkpoint WHERE id=1').fetchone()
            if old and (old[0]!=settings or old[1]!=initial):raise ValueError('Origen o parámetros diferentes del punto de control.')
            pos,total,omitted=old[2:] if old else (start,None,0)
            if not old:
                with c:c.execute('INSERT INTO checkpoint VALUES(1,?,?,?,?,0)',(settings,initial,start,None))
            count=0;cursor=start
            for a,b,report,rows in c.execute('SELECT start,stop,report,rows FROM batches ORDER BY start'):
                if a!=cursor or not a<b<=pos:raise ValueError('Secuencia de lotes inválida.')
                cursor=b;count+=len(json.loads(rows))
            if cursor!=pos:raise ValueError('Punto de control incompleto.')
            with p.open('rb') as f:
                volume=ExtVolume(f,offset,p.stat().st_size,cancel) if ext else None
                while pos<start+limit and (total is None or pos<total) and (not ext or count<X.MAX_CANDIDATES):
                    E.check(cancel);rows=[];n=min(BATCH,start+limit-pos)
                    if ext:
                        r=X.scan_volume(volume,rows.append,pos,n,X.MAX_CANDIDATES-count,log);nxt=r['siguiente_inodo'];total=r['inodos_totales']+1;omitted+=r['omitidos']
                    else:
                        r=F.inspect(f,offset,p.stat().st_size,rows.append,pos,n,cancel,log);nxt=r['siguiente_bloque'];total=r['bloques_totales']
                    if not pos<nxt<=start+limit:raise ValueError('Motor no avanzó correctamente.')
                    with c:
                        c.execute('INSERT INTO batches VALUES(?,?,?,?)',(pos,nxt,json.dumps(r),json.dumps(rows)))
                        c.execute('UPDATE checkpoint SET pos=?,total=?,omitted=? WHERE id=1',(nxt,total,omitted))
                    pos=nxt;count+=len(rows);progress(pos-start,min(limit,total-start));log(f'Lote verificado y guardado: {pos}.')
            if E.sha256(p,cancel)!=initial:raise IOError('Origen modificado durante el inventario.')
            temp=case/('.'+uuid.uuid4().hex+'.tmp')
            try:
                with temp.open('x',encoding='utf-8-sig',newline='') as out:
                    w=csv.DictWriter(out,fieldnames=X.FIELDS if ext else F.FIELDS);w.writeheader()
                    for (rows,) in c.execute('SELECT rows FROM batches ORDER BY start'):
                        E.check(cancel);w.writerows(json.loads(rows))
                    out.flush();os.fsync(out.fileno())
                digest=E.sha256(temp,cancel);os.replace(temp,target)
            finally:temp.unlink(missing_ok=True)
            status='completo' if pos==total and start==(1 if ext else 0) and not omitted else 'parcial'
            E.end_case(case,status,sha256_origen=initial,sha256_csv=digest,siguiente=pos,registros=count,omitidos=omitted,origen_sin_cambios=True,nota='Inventario de metadatos; no certifica archivos eliminados ni asignación F2FS actual.')
            return case
        except E.Cancelled:status='cancelado'
        except Exception as exc:err=str(exc);log(err)
        E.end_case(case,status,siguiente=pos,error=err,origen_sin_cambios=False,nota='Lotes provisionales conservados; no validados como conjunto.')
        return case
