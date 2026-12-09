"""Resumable read-only signature scanning of authorized local image copies.
Persist the next signature-search byte and committed candidates in a SQLite journal.
"""
from pathlib import Path
from contextlib import closing
import csv, json, os, sqlite3, uuid
import engine as E, projects as P, profiles, formats
from images import SplitImage

FIELDS=['offset_decimal','offset_hex','tipo','bytes','sha256','validacion','archivo']
WINDOW=4*E.MIB; LOOKAHEAD=19

def locate(reader,off,kind,size,cap,cancel):
    limit=min(cap,size-off)
    if kind=='riff':end,kind=formats.riff_end(reader,off,limit,cancel,E.check);note='estructura RIFF; contenido no decodificado'
    elif kind=='gif':end=formats.gif_end(reader,off,limit,cancel,E.check);note='estructura GIF; píxeles no decodificados'
    elif kind=='mp4':end=formats.mp4_end(reader,off,limit,cancel,E.check);note='cajas contiguas ISO BMFF; reproducción no verificada'
    elif kind=='ebml':end,kind=formats.ebml_end(reader,off,limit,cancel,E.check);note='EBML de tamaño definido; pistas no decodificadas'
    elif kind=='sqlite':end=formats.sqlite_end(reader,off,limit);note='cabecera y tamaño declarado; integridad no verificada'
    else:end,note=E.carve_end(reader,off,kind,limit,cancel)
    return end,kind,note

def manifest(c,case):
    target=case/'hallazgos.csv';tmp=case/('.manifest_'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(FIELDS)
            for off,kind,n,h,note,path in c.execute('SELECT off,kind,size,digest,note,path FROM candidates ORDER BY off,kind'):
                w.writerow([off,hex(off),kind,n,h,note,path])
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,target)
    finally:tmp.unlink(missing_ok=True)

def run(source,output,max_mib=64,max_candidates=10000,log=print,cancel=None,*,authorized=False,progress=lambda p,t:None,kinds=None):
    if not authorized:raise PermissionError('Se requiere autorización expresa.')
    if not 1<=max_mib<=1024 or not 1<=max_candidates<=10_000_000:raise ValueError('Límites inválidos.')
    split=isinstance(source,SplitImage);source=source if split else P.no_links(source).resolve(strict=True)
    for p in source.parts if split else [source]:
        P.no_links(p);E.separate(p,output)
        if not profiles.plain(p):raise ValueError('Origen no regular.')
    size=source.stat().st_size;case=P.no_links(Path(output)/'raw_checkpoint');case.mkdir(exist_ok=True);recovered=P.no_links(case/'recuperados');recovered.mkdir(exist_ok=True)
    for p in (case/'caso.json',case/'progreso.sqlite',case/'hallazgos.csv'):P.no_links(p)
    if not (case/'caso.json').exists():E.jsonwrite(case/'caso.json',{'version':E.VERSION,'modo':'raw_reanudable','origen':str(source),'inicio_utc':E.utc(),'estado':'en_proceso'})
    if kinds is not None:kinds=frozenset(kinds)
    settings={'paths':[str(p) for p in source.parts] if split else [str(source)],'size':size,'max_mib':max_mib,'max_candidates':max_candidates}
    if kinds is not None:settings['kinds']=sorted(kinds)
    with closing(sqlite3.connect(case/'progreso.sqlite')) as c:
        c.execute('PRAGMA synchronous=FULL');c.execute('PRAGMA journal_mode=DELETE');c.executescript('CREATE TABLE IF NOT EXISTS progress(id INTEGER PRIMARY KEY CHECK(id=1),settings TEXT NOT NULL,digest TEXT NOT NULL,cursor INTEGER NOT NULL,hits INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS candidates(off INTEGER,kind TEXT,size INTEGER,digest TEXT,note TEXT,path TEXT,PRIMARY KEY(off,kind));')
        old=c.execute('SELECT settings,digest,cursor,hits FROM progress WHERE id=1').fetchone();pos=old[2] if old else 0;hits=old[3] if old else 0;initial=old[1] if old else None;status='completo';error=None;final=None
        try:
            if old and json.loads(old[0])!=settings:raise ValueError('Origen, orden de partes o límites diferentes del punto de control.')
            log('Verificando SHA-256 de la imagen antes de escanear…');digest=E.sha256(source,cancel)
            if old and initial!=digest:status='origen_modificado';final=digest;raise IOError('La imagen cambió desde el punto de control.')
            initial=digest
            if not old:
                with c:c.execute('INSERT INTO progress VALUES(1,?,?,0,0)',(json.dumps(settings,sort_keys=True),initial))
            if not 0<=pos<=size or not 0<=hits<=max_candidates:raise ValueError('Punto de control inválido.')
            for path,n,h in c.execute('SELECT path,size,digest FROM candidates'):
                E.check(cancel);p=P.no_links(case/path)
                if p.parent!=recovered or not profiles.plain(p) or p.stat().st_size!=n or E.sha256(p,cancel)!=h:raise IOError('Candidato previo alterado o ausente.')
            log(f'Escaneo desde byte {pos:,}/{size:,}.');progress(pos,size)
            def commit(cursor,newhits,row=None):
                with c:
                    if row:c.execute('INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,?)',row)
                    c.execute('UPDATE progress SET cursor=?,hits=? WHERE id=1',(cursor,newhits))
            with source.open('rb') as scanner,source.open('rb') as reader:
                while pos<size and hits<max_candidates:
                    E.check(cancel);base=pos;scanner.seek(base);data=scanner.read(min(WINDOW+LOOKAHEAD,size-base));boundary=min(WINDOW,size-base)
                    if len(data)<boundary:raise IOError('Origen truncado durante escaneo.')
                    for m in E.MAGIC.finditer(data):
                        if m.start()>=boundary or hits>=max_candidates:break
                        E.check(cancel);off=base+m.start();kind=E.SIGNATURES[m.group()];off-=4 if kind=='mp4' else 0;row=None
                        if off>=0:
                            end,kind,note=locate(reader,off,kind,size,max_mib*E.MIB,cancel)
                            if end is not None and off<end<=size and (kinds is None or kind in kinds):
                                dest=P.no_links(recovered/f'{off:016x}.{kind}');tmp=recovered/('.partial_'+uuid.uuid4().hex)
                                try:
                                    h=E.copy_range(reader,off,end,tmp,cancel)
                                    # Flush only the derived staging file with a writable handle (Windows).
                                    with tmp.open('r+b') as f:os.fsync(f.fileno())
                                    if dest.exists():
                                        if not profiles.plain(dest) or dest.stat().st_size!=end-off or E.sha256(dest,cancel)!=h:raise IOError('Candidato no registrado incompatible; no se sobrescribe.')
                                    else:tmp.rename(dest)
                                    row=(off,kind,end-off,h,note,dest.relative_to(case).as_posix())
                                finally:tmp.unlink(missing_ok=True)
                        newpos=base+m.end();commit(newpos,hits+1,row);pos=newpos;hits+=1
                    if hits<max_candidates:
                        pos=max(pos,base+boundary);commit(pos,hits)
                    progress(pos,size)
                if pos<size:status='parcial_limite'
            log('Verificando SHA-256 final…');final=E.sha256(source,cancel)
            if final!=initial:status='origen_modificado'
        except E.Cancelled:status='cancelado';log('Punto de control conservado.')
        except Exception as exc:
            if status!='origen_modificado':status='error'
            error=str(exc);log(error)
        manifest(c,case);count=c.execute('SELECT count(*) FROM candidates').fetchone()[0]
        E.end_case(case,status,bytes_origen=size,sha256_inicial=initial,sha256_final=final,origen_sin_cambios=final is not None and final==initial,bytes_escaneados=pos,firmas_examinadas=hits,candidatos_guardados=count,error=error,alcance='Firmas binarias sobre copia autorizada; no prueban eliminación ni contenido completo.')
        return case
