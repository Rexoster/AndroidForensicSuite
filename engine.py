"""Local, non-invasive forensic analysis of authorized copies. Python 3.10+."""
from __future__ import annotations
import formats
from images import SplitImage
import csv, hashlib, json, os, re, shutil, sqlite3, struct, subprocess, tempfile, time, zlib
from pathlib import Path
from datetime import datetime, timezone

VERSION = '0.41.0'
MIB = 1024 * 1024
SIGNATURES = {b'\xff\xd8\xff': 'jpg', b'\x89PNG\r\n\x1a\n': 'png', b'%PDF-': 'pdf', b'PK\x03\x04': 'zip', b'RIFF':'riff', b'GIF87a':'gif', b'GIF89a':'gif', b'ftyp':'mp4', b'\x1a\x45\xdf\xa3':'ebml', b'SQLite format 3\x00':'sqlite'}
MAGIC = re.compile(b'|'.join(re.escape(s) for s in SIGNATURES))
ASCII = re.compile(rb'[\x20-\x7e]{8,}')

class Cancelled(Exception): pass

def utc(): return datetime.now(timezone.utc).isoformat()
def check(cancel):
    if cancel and cancel.is_set(): raise Cancelled('Operación cancelada')
def sha256(path, cancel=None):
    h = hashlib.sha256()
    with (path.open('rb') if isinstance(path, SplitImage) else open(path, 'rb')) as f:
        while (b := f.read(4*MIB)):
            check(cancel); h.update(b)
    return h.hexdigest()
def jsonwrite(path, obj):
    path=Path(path); fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(obj,f,ensure_ascii=False,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally: Path(name).unlink(missing_ok=True)
def new_case(output, mode, source):
    output = Path(output).resolve(); output.mkdir(parents=True, exist_ok=True)
    p = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('caso_%Y%m%d_%H%M%S_'), dir=output))
    jsonwrite(p/'caso.json', {'version': VERSION, 'modo': mode, 'origen': str(source), 'inicio_utc': utc(), 'estado':'en_proceso'})
    return p

def end_case(case, status, **details):
    p=case/'caso.json'; d=json.loads(p.read_text(encoding='utf-8')); d.update(estado=status, fin_utc=utc(), **details); jsonwrite(p,d)

def separate(source, output):
    s=Path(source).resolve(); o=Path(output).resolve()
    if s.is_dir() and (o==s or s in o.parents): raise ValueError('La salida no puede estar dentro del origen.')
    if s==o: raise ValueError('El origen y la salida deben ser distintos.')

def bounded_end(f, start, cap, marker, cancel):
    f.seek(start); consumed=0; tail=b''
    while consumed<cap:
        check(cancel); b=f.read(min(256*1024,cap-consumed))
        if not b: break
        data=tail+b; i=data.find(marker)
        if i>=0: return start+consumed-len(tail)+i+len(marker)
        consumed+=len(b); tail=data[-(len(marker)-1):]
    return None

def png_end(f, start, cap, cancel):
    f.seek(start+8); first=True; seen_idat=False
    while f.tell()+12-start<=cap:
        check(cancel); h=f.read(8)
        if len(h)!=8: return None
        n, kind=struct.unpack('>I4s',h)
        if not re.fullmatch(rb'[A-Za-z]{4}',kind) or n>cap-(f.tell()-start)-4: return None
        if first and (kind!=b'IHDR' or n!=13): return None
        crc=zlib.crc32(kind); left=n
        while left:
            check(cancel); b=f.read(min(left,256*1024))
            if not b: return None
            crc=zlib.crc32(b,crc); left-=len(b)
        expected=f.read(4)
        if len(expected)!=4 or crc!=struct.unpack('>I',expected)[0]: return None
        first=False; seen_idat |= kind==b'IDAT'
        if kind==b'IEND': return f.tell() if n==0 and seen_idat else None
    return None

def zip_end(f,start,cap,cancel):
    # Classical single-disk ZIP only; validate directory offsets, not member contents.
    pos=start+4; end_limit=start+cap
    while pos<end_limit:
        end=bounded_end(f,pos,end_limit-pos,b'PK\x05\x06',cancel)
        if end is None: return None
        eocd=end-4; f.seek(end); hdr=f.read(18)
        if len(hdr)!=18: return None
        disk, cd_disk, count1, count2, size, offset, comment=struct.unpack('<4H2IH',hdr)
        finish=end+18+comment
        if disk==cd_disk==0 and count1==count2 and count1>0 and start+offset+size==eocd and finish<=end_limit:
            f.seek(start+offset)
            if f.read(4)==b'PK\x01\x02': return finish
        pos=end
    return None

def carve_end(f, offset, kind, cap, cancel):
    if kind=='png': return png_end(f,offset,cap,cancel), 'estructura y CRC de chunks'
    if kind=='zip': return zip_end(f,offset,cap,cancel), 'directorio central clásico; contenido no verificado'
    if kind=='jpg': return bounded_end(f,offset+3,cap-3,b'\xff\xd9',cancel), 'firmas; puede estar truncado o ser miniatura'
    return bounded_end(f,offset+5,cap-5,b'%%EOF',cancel), 'firmas; puede contener solo una revisión PDF'

def copy_range(f, start, end, dest, cancel):
    f.seek(start); h=hashlib.sha256(); left=end-start
    try:
        with open(dest,'xb') as out:
            while left:
                check(cancel); b=f.read(min(MIB,left))
                if not b: raise IOError('Origen terminó antes del rango esperado')
                out.write(b); h.update(b); left-=len(b)
    except BaseException:
        dest.unlink(missing_ok=True); raise
    return h.hexdigest()

def carve_image(source, output, max_mib=64, max_candidates=10000, log=print, cancel=None, *, kinds=None):
    if kinds is not None:
        kinds=frozenset(kinds)
        if not kinds or not kinds <= {"jpg","png","pdf","zip","wav","webp","avi","gif","mp4","mkv","webm","sqlite"}: raise ValueError("Tipos de firma inválidos.")
    split=isinstance(source,SplitImage)
    if split:
        for part in source.parts: separate(part,output)
    else: source=Path(source).resolve(); separate(source,output)
    if not source.is_file(): raise ValueError('Selecciona un archivo de imagen existente.')
    if not 1<=max_mib<=1024 or max_candidates<1: raise ValueError('Límites inválidos.')
    case=new_case(output,'imagen_RAW_dividida' if split else 'imagen_RAW',source); recovered=case/'recuperados'; recovered.mkdir()
    count=0; hits=0; processed=0; complete=True; size=source.stat().st_size; cap=max_mib*MIB
    try:
        log(f'Caso: {case}'); log('Calculando SHA-256 inicial...')
        if split:
            digest,initial_parts=source.hash_manifest(check,cancel); jsonwrite(case/'partes_iniciales.json',initial_parts)
        else: digest=sha256(source,cancel)
        with source.open('rb') as scanner, source.open('rb') as reader, (case/'hallazgos.csv').open('w',encoding='utf-8-sig',newline='') as out:
            w=csv.writer(out); w.writerow(['offset_decimal','offset_hex','tipo','bytes','sha256','validacion','archivo'])
            pos=0; tail=b''; last=0
            while (chunk:=scanner.read(4*MIB)):
                check(cancel); data=tail+chunk; base=pos-len(tail)
                for m in MAGIC.finditer(data):
                    off=base+m.start()
                    if m.end()<=len(tail): continue
                    check(cancel); kind=SIGNATURES[m.group()]
                    if kind=='mp4': off-=4
                    if off<0: continue
                    if kinds is not None:
                        if kind=='riff':
                            reader.seek(off+8); possible={b'WAVE':'wav',b'WEBP':'webp',b'AVI ':'avi'}.get(reader.read(4))
                            if possible not in kinds: continue
                        elif kind=='ebml':
                            if not kinds.intersection(('mkv','webm')): continue
                        elif kind not in kinds: continue
                    hits+=1
                    if hits>max_candidates: complete=False; break
                    if kind=='riff':
                        end,kind=formats.riff_end(reader,off,min(cap,size-off),cancel,check); validation='estructura RIFF; contenido no decodificado'
                    elif kind=='gif': end=formats.gif_end(reader,off,min(cap,size-off),cancel,check); validation='estructura GIF; píxeles no decodificados'
                    elif kind=='mp4': end=formats.mp4_end(reader,off,min(cap,size-off),cancel,check); validation='cajas contiguas ISO BMFF; reproducción no verificada'
                    elif kind=='ebml':
                        end,kind=formats.ebml_end(reader,off,min(cap,size-off),cancel,check); validation='EBML de tamaño definido; pistas no decodificadas'
                    elif kind=='sqlite': end=formats.sqlite_end(reader,off,min(cap,size-off)); validation='cabecera y tamaño declarado; integridad no verificada'
                    else: end,validation=carve_end(reader,off,kind,min(cap,size-off),cancel)
                    if end is None or end>size or end<=off or (kinds is not None and kind not in kinds): continue
                    dest=recovered/f'{off:016x}.{kind}'; h=copy_range(reader,off,end,dest,cancel)
                    count+=1; w.writerow([off,hex(off),kind,end-off,h,validation,str(dest.relative_to(case))]); out.flush()
                if not complete: break
                pos+=len(chunk); processed=pos; tail=data[-19:]
                if pos-last>=64*MIB or pos==size:
                    log(f'Escaneo: {pos:,}/{size:,} bytes; {count} candidatos guardados'); last=pos
        log('Verificando nuevamente el origen...')
        if split:
            final,final_parts=source.hash_manifest(check,cancel); jsonwrite(case/'partes_finales.json',final_parts); same=digest==final and initial_parts==final_parts
        else:
            final=sha256(source,cancel); same=digest==final
        end_case(case,'origen_modificado' if not same else ('completo' if complete else 'parcial_limite'), bytes_origen=size, sha256_inicial=digest,sha256_final=final, origen_sin_cambios=same, candidatos_guardados=count, firmas_examinadas=min(hits,max_candidates),bytes_escaneados=processed,limite_mib_por_candidato=max_mib, limite_firmas=max_candidates,tipos_seleccionados=sorted(kinds) if kinds is not None else None)
        log(f'Fin: {count} candidatos. Origen sin cambios: {same}.'); return case
    except Cancelled:
        end_case(case,'cancelado',candidatos_guardados=count); log(f'Caso parcial: {case}'); return case
    except Exception as e:
        end_case(case,'error',error=str(e),candidatos_guardados=count); raise

def safe_value(v):
    if isinstance(v,bytes): return {'blob_bytes':len(v),'hex_prefijo':v[:4096].hex(),'truncado':len(v)>4096}
    return v

def qident(name): return '"'+name.replace('"','""')+'"'

def csv_text(s):
    # Prevent spreadsheet formula interpretation of untrusted recovered text.
    return "'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s

def text_hits(data, base, kind, writer, page, limit):
    n=0
    for m in ASCII.finditer(data):
        if n>=limit: break
        writer.writerow([kind,page,base+m.start(),csv_text(m.group()[:512].decode('ascii')),len(m.group()),len(m.group())>512]); n+=1
    return n

def sqlite_residual(db, wal, target, cancel, limit=100000):
    n=0; notes=[]
    with target.open('w',encoding='utf-8-sig',newline='') as out, db.open('rb') as f:
        w=csv.writer(out); w.writerow(['fuente','pagina','offset_en_archivo','texto_ASCII_candidato','longitud','truncado'])
        h=f.read(100)
        if len(h)!=100 or h[:16]!=b'SQLite format 3\x00': return {'fragmentos':0,'notas':['Cabecera SQLite inválida o cifrada']}
        page=int.from_bytes(h[16:18],'big'); page=65536 if page==1 else page
        if page<512 or page>65536 or page&(page-1): return {'fragmentos':0,'notas':['Tamaño de página inválido']}
        total=db.stat().st_size//page; trunk=int.from_bytes(h[32:36],'big'); seen=set()
        def scan(p, start=0):
            nonlocal n
            if p<1 or p>total or p in seen or n>=limit: return
            seen.add(p); f.seek((p-1)*page); d=f.read(page); n+=text_hits(d[start:],(p-1)*page+start,'freelist',w,p,limit-n)
        while 1<=trunk<=total and trunk not in seen and n<limit:
            check(cancel); f.seek((trunk-1)*page); d=f.read(page)
            if len(d)!=page: break
            nxt, cnt=struct.unpack('>II',d[:8]); max_cnt=(page-8)//4
            if cnt>max_cnt: notes.append('Freelist inválida; recorrido detenido'); break
            scan(trunk,8+cnt*4)
            for i in range(cnt):
                check(cancel); scan(struct.unpack_from('>I',d,8+i*4)[0])
            trunk=nxt
        # Scan only bounded unallocated regions and freeblocks on recognized table-leaf pages.
        for p in range(1,total+1):
            check(cancel)
            if n>=limit: break
            if p in seen: continue
            f.seek((p-1)*page); d=f.read(page); hpos=100 if p==1 else 0
            if len(d)!=page or d[hpos]!=13: continue
            first, cells, content=struct.unpack_from('>HHH',d,hpos+1)
            content=content or 65536; usable=page-h[20]; ptrend=hpos+8+2*cells
            if not ptrend<=content<=usable: continue
            n+=text_hits(d[ptrend:content],(p-1)*page+ptrend,'btree_no_asignado',w,p,limit-n)
            visited=set()
            while first and first not in visited and n<limit:
                check(cancel)
                if not content<=first<=usable-4: break
                visited.add(first); nxt,length=struct.unpack_from('>HH',d,first)
                if length<4 or first+length>usable or (nxt and nxt<first+length): break
                n+=text_hits(d[first+4:first+length],(p-1)*page+first+4,'btree_freeblock',w,p,limit-n); first=nxt
        journal=Path(str(db)+'-journal')
        if journal.exists() and n<limit:
            with journal.open('rb') as jf:
                offset=0
                while n<limit:
                    check(cancel); data=jf.read(65536)
                    if not data: break
                    n+=text_hits(data,offset,'journal_no_validado',w,0,limit-n); offset+=len(data)
            notes.append('Journal: fragmentos ASCII sin validar transacciones; pueden contener registros actuales.')
        if wal.exists() and n<limit:
            with wal.open('rb') as wf:
                wh=wf.read(32)
                if len(wh)==32 and wh[:4] in (b'7\x7f\x06\x82',b'7\x7f\x06\x83') and int.from_bytes(wh[8:12],'big')==page:
                    while n<limit:
                        check(cancel); frame=wf.tell(); fh=wf.read(24); d=wf.read(page) if len(fh)==24 else b''
                        if len(d)!=page: break
                        p=int.from_bytes(fh[:4],'big'); n+=text_hits(d,frame+24,'WAL_no_validado',w,p,limit-n)
                    notes.append('WAL: frames físicos sin validar checksum, commit ni vigencia; pueden incluir datos actuales.')
                else: notes.append('Cabecera WAL no reconocida.')
    return {'fragmentos':n,'limite_alcanzado':n>=limit,'notas':notes}

def analyze_sqlite(source, dest, cancel=None, row_limit=10000):
    dest.mkdir(parents=True,exist_ok=True); report={'origen':str(source),'tablas':[],'errores':[]}
    with tempfile.TemporaryDirectory(prefix='afs_') as td:
        db=Path(td)/'copia.db'; shutil.copyfile(source,db)
        for suffix in ('-wal','-journal'):
            side=Path(str(source)+suffix)
            if side.is_file() and not side.is_symlink(): shutil.copyfile(side,Path(str(db)+suffix))
        # Residual scan before SQLite can process working sidecars.
        report['residuos']=sqlite_residual(db,Path(str(db)+'-wal'),dest/'fragmentos.csv',cancel)
        try:
            import sqlite_history
            report['historial_estructurado']=sqlite_history.analyze(db,dest,cancel)
        except (ValueError,OSError) as e:
            report['errores'].append('Historial SQLite: '+str(e))
        try:
            import sqlite_snapshot
            report['snapshot_commit']=sqlite_snapshot.reconstruct(db,dest,cancel)
        except (ValueError,OSError,sqlite3.Error) as e:
            report['errores'].append('Snapshot SQLite: '+str(e)); check(cancel)
        try:
            con=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
            try:
                con.execute('PRAGMA query_only=ON'); con.execute('PRAGMA trusted_schema=OFF')
                con.set_progress_handler(lambda: int(bool(cancel and cancel.is_set())),10000)
                for pragma in ('page_size','page_count','freelist_count','user_version'):
                    report[pragma]=con.execute('PRAGMA '+pragma).fetchone()[0]
                tables=con.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
                for i,(name,ddl) in enumerate(tables):
                    check(cancel); entry={'nombre':name,'schema':ddl,'filas_exportadas':0}; report['tablas'].append(entry)
                    if ddl and ddl.lstrip().upper().startswith('CREATE VIRTUAL TABLE'):
                        entry['omitida']='Tabla virtual'; continue
                    try:
                        cur=con.execute('SELECT * FROM '+qident(name)+' LIMIT ?', (row_limit+1,)); entry['columnas']=[x[0] for x in cur.description]
                        filename=f'tabla_{i:04d}.jsonl'; entry['archivo']=filename
                        with (dest/filename).open('w',encoding='utf-8') as out:
                            for j,row in enumerate(cur):
                                check(cancel)
                                if j==row_limit: entry['limitada']=True; break
                                out.write(json.dumps([safe_value(v) for v in row],ensure_ascii=False)+'\n'); entry['filas_exportadas']+=1
                    except sqlite3.Error as e: entry['error']=str(e); check(cancel)
            finally: con.close()
        except sqlite3.Error as e: report['errores'].append(str(e)); check(cancel)
    jsonwrite(dest/'sqlite.json',report); return report

def inventory(source, output, sqlite_enabled=True, log=print, cancel=None):
    source=Path(source).resolve(); separate(source,output)
    if not source.is_dir(): raise ValueError('Selecciona una carpeta existente.')
    case=new_case(output,'carpeta',source); count=0; errors=0; dbs=0
    try:
        log(f'Caso: {case}')
        with (case/'inventario.csv').open('w',newline='',encoding='utf-8-sig') as out:
            w=csv.writer(out); w.writerow(['ruta_relativa','bytes','mtime_utc','sha256','tipo','error'])
            def walk_error(e):
                nonlocal errors
                errors+=1; w.writerow([csv_text(str(e.filename)),'','','','',csv_text(str(e))])
            for root,dirs,files in os.walk(source,followlinks=False,onerror=walk_error):
                check(cancel); dirs[:]=[d for d in dirs if not (Path(root)/d).is_symlink() and not getattr(Path(root)/d,'is_junction',lambda:False)()]
                for name in files:
                    check(cancel); p=Path(root)/name
                    if p.is_symlink() or not p.is_file(): continue
                    rel=str(p.relative_to(source)); size=''; mtime=''; digest=''; kind='archivo'
                    try:
                        stat=p.stat(); size=stat.st_size; mtime=datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(); digest=sha256(p,cancel)
                        with p.open('rb') as f: magic=f.read(16)
                        if magic==b'SQLite format 3\x00': kind='sqlite'
                        else:
                            for sig,t in SIGNATURES.items():
                                if magic.startswith(sig): kind=t; break
                        w.writerow([csv_text(rel),size,mtime,digest,kind,'']); count+=1
                        if sqlite_enabled and kind=='sqlite':
                            dbs+=1; log(f'Analizando SQLite: {rel}'); analyze_sqlite(p,case/'sqlite'/f'db_{dbs:05d}',cancel)
                        if count%100==0: log(f'{count} archivos inventariados')
                    except (OSError,ValueError,sqlite3.Error) as e:
                        errors+=1; w.writerow([csv_text(rel),size,mtime,digest,kind,csv_text(str(e))])
        end_case(case,'completo_con_errores' if errors else 'completo',archivos=count,bases_sqlite=dbs,errores=errors); log(f'Fin: {count} archivos, {dbs} bases SQLite, {errors} errores.'); return case
    except Cancelled:
        end_case(case,'cancelado',archivos=count,bases_sqlite=dbs,errores=errors); log(f'Caso parcial: {case}'); return case
    except Exception as e:
        end_case(case,'error',error=str(e)); raise

def adb_devices(adb='adb'):
    return subprocess.run([adb,'devices','-l'],capture_output=True,text=True,timeout=20,check=True).stdout

def adb_copy(adb, serial, output, log=print, cancel=None):
    if not serial or serial.startswith('-') or any(c.isspace() for c in serial): raise ValueError('Número de serie ADB inválido.')
    case=new_case(output,'ADB_almacenamiento_compartido',serial); folder=case/'copia'; folder.mkdir()
    try:
        log(f'Caso: {case}'); log('Copiando almacenamiento compartido autorizado. No es una imagen física.')
        with (case/'adb.log').open('wb') as f:
            p=subprocess.Popen([adb,'-s',serial,'pull','/sdcard/.',str(folder)],stdout=f,stderr=subprocess.STDOUT)
            try:
                while p.poll() is None:
                    check(cancel); time.sleep(.2)
            finally:
                if p.poll() is None:
                    p.terminate()
                    try: p.wait(timeout=5)
                    except subprocess.TimeoutExpired: p.kill(); p.wait()
        if p.returncode!=0: raise RuntimeError(f'ADB terminó con código {p.returncode}; revisa adb.log. La copia parcial se conserva en {case}')
        report=inventory(folder,case,True,log,cancel); state=json.loads((report/'caso.json').read_text(encoding='utf-8'))['estado']; end_case(case,state,subcaso=str(report.relative_to(case))); return case
    except Cancelled:
        end_case(case,'cancelado'); log(f'Copia parcial: {case}'); return case
    except Exception as e:
        end_case(case,'error',error=str(e)); raise
