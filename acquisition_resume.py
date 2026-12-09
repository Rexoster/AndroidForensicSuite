"""Read-only acquisition of authorized shared-storage files; durable per-file checkpoints.
No root, device writes, or protected app storage access. A folder adapter supports testing.
"""
from pathlib import Path, PurePosixPath
import csv, hashlib, json, os, re, shlex, shutil, sqlite3, subprocess, time, tempfile
from contextlib import closing
import engine as E
import automatic, advanced, profiles, projects

MAX_FILES=200000
MAX_LIST=64*1024*1024
FILTERS={'acquire':None,'all':None,**profiles.CATEGORIES}

def valid_rel(name):
    if not isinstance(name,str) or not name or name.startswith('/') or '\\' in name: raise ValueError('Ruta no portable')
    parts=name.split('/')
    if any(not p or p in ('.','..') or p!=p.rstrip(' .') or re.search(r'[<>:"|?*\x00-\x1f]',p) or p.split('.')[0].upper() in {'CON','PRN','AUX','NUL','CONIN$','CONOUT$',*(f'COM{i}' for i in '123456789¹²³'),*(f'LPT{i}' for i in '123456789¹²³')} for p in parts): raise ValueError('Ruta no portable: '+name[:200])
    return Path(*parts)

class Folder:
    def __init__(self,root):self.root=projects.no_links(root).resolve(strict=True); self.identity={'kind':'folder','root':str(self.root)}
    def path(self,name):return projects.no_links(self.root/valid_rel(name))
    def names(self,cancel):
        errors=[]; result=[p.relative_to(self.root).as_posix() for p in profiles.walk(self.root,errors,cancel)]
        if errors:raise IOError('Inventario incompleto: '+errors[0])
        return result
    def stat(self,name,cancel):
        E.check(cancel); p=self.path(name); s=p.stat()
        if not profiles.plain(p):raise ValueError('Origen no regular')
        return s.st_size,s.st_mtime_ns
    def digest(self,name,cancel):return E.sha256(self.path(name),cancel)
    def pull(self,name,dst,cancel):
        size,mtime=self.stat(name,cancel)
        with dst.open('xb'):pass
        self.pull_from(name,dst,0,size,cancel)
    def prefix_digest(self,name,length,cancel):
        h=hashlib.sha256();remaining=length
        with self.path(name).open('rb') as f:
            while remaining:
                E.check(cancel);b=f.read(min(4*E.MIB,remaining))
                if not b:raise IOError('Prefijo de origen incompleto')
                h.update(b);remaining-=len(b)
        return h.hexdigest()
    def pull_from(self,name,dst,offset,size,cancel):
        with self.path(name).open('rb') as f,dst.open('ab') as g:
            f.seek(offset);remaining=size-offset
            while remaining:
                E.check(cancel);b=f.read(min(4*E.MIB,remaining))
                if not b:raise IOError('Origen truncado')
                g.write(b);remaining-=len(b)
            g.flush();os.fsync(g.fileno())
        st=self.path(name).stat();os.utime(dst,ns=(st.st_atime_ns,st.st_mtime_ns))

class Android:
    def __init__(self,adb,device,authorized=False):
        if not authorized:raise PermissionError('Se requiere autorización expresa')
        self.exe=automatic.resolve_adb(adb); self.device=automatic.select_ready(automatic.discover(self.exe),device['serial']); self.transport=self.device.get('transport_id','')
        if device.get('transport_id') and self.transport!=device['transport_id']:raise ValueError('La conexión cambió; selecciona nuevamente el equipo.')
        self.selector=['-t',self.transport] if self.transport.isdecimal() else ['-s',self.device['serial']]
        self.identity={'kind':'usb','serial':self.device['serial'],'product':self.device.get('product',''),'model':self.device.get('model','')}
    def check_device(self):
        now=automatic.select_ready(automatic.discover(self.exe),self.device['serial'])
        if self.transport and now.get('transport_id')!=self.transport:raise IOError('Transporte USB cambiado: reconecta y reanuda expresamente.')
    def command(self,args,cancel,timeout=300,limit=MAX_LIST):
        E.check(cancel)
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            proc=subprocess.Popen([self.exe,*self.selector,*args],stdout=output,stderr=errors,**automatic.options()); start=time.monotonic()
            try:
                while proc.poll() is None:
                    E.check(cancel)
                    if time.monotonic()-start>timeout:raise TimeoutError('ADB excedió el tiempo máximo; puedes reanudar.')
                    if output.tell()>limit:raise IOError('Salida ADB excede el límite de seguridad.')
                    time.sleep(.1)
                E.check(cancel); errors.seek(0); detail=errors.read(4096).decode('utf-8','replace')
                if proc.returncode:raise IOError('ADB: '+detail.strip()[:500]+f' (código {proc.returncode})')
                output.seek(0); data=output.read(limit+1)
                if len(data)>limit:raise IOError('Salida ADB demasiado grande')
                return data
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    def shell(self,command,cancel,timeout=300,limit=MAX_LIST):return self.command(['shell','-T',command],cancel,timeout,limit)
    def names(self,cancel):
        self.check_device(); data=self.shell(r'find /sdcard/ \( -path /sdcard/Android/data -o -path /sdcard/Android/obb \) -prune -o -type f -print0',cancel)
        if data and not data.endswith(b'\0'):raise IOError('Inventario ADB incompleto')
        result=[]
        for v in data.split(b'\0'):
            if not v:continue
            text=v.decode('utf-8','strict')
            if not text.startswith('/sdcard/'):raise ValueError('Ruta fuera del almacenamiento compartido')
            result.append(text[len('/sdcard/'):])
        return result
    def remote(self,name):
        valid_rel(name);parts=name.casefold().split('/')
        if parts[:2] in (['android','data'],['android','obb']):raise PermissionError('No se adquieren directorios de aplicaciones protegidos.')
        return '/sdcard/'+name
    def stat(self,name,cancel):
        path=shlex.quote(self.remote(name)); data=self.shell(f'test -f {path} && test ! -L {path} && stat -c "%s %Y" {path}',cancel,30,4096).decode('ascii','strict').strip().split()
        if len(data)!=2:raise IOError('No se pudo comprobar el archivo remoto')
        size,mtime=map(int,data)
        if size<0:raise ValueError('Tamaño remoto inválido')
        return size,mtime
    def digest(self,name,cancel):
        # Feed bytes via stdin so filenames with unusual shell characters never enter the hash output.
        raw=self.shell('sha256sum < '+shlex.quote(self.remote(name)),cancel,1800,4096)
        h=raw.split()[0].decode('ascii') if raw.split() else ''
        if not re.fullmatch('[a-fA-F0-9]{64}',h):raise IOError('SHA-256 remoto no disponible; no se afirma integridad.')
        return h.lower()
    def pull(self,name,dst,cancel):self.check_device();self.command(['pull','-a',self.remote(name),str(dst)],cancel,7200,1024*1024)
    def prefix_digest(self,name,length,cancel):
        self.check_device();path=shlex.quote(self.remote(name))
        data=self.shell(f'head -c {int(length)} {path} | sha256sum',cancel,1800,4096)
        h=data.split()[0].decode('ascii') if data.split() else ''
        if not re.fullmatch('[a-fA-F0-9]{64}',h):raise IOError('No se pudo verificar prefijo remoto')
        return h.lower()
    def pull_from(self,name,dst,offset,size,cancel):
        self.check_device();path=shlex.quote(self.remote(name));E.check(cancel)
        # exec-out preserves binary bytes; only the authorized shared-storage path is read.
        with dst.open('ab',buffering=0) as out,tempfile.TemporaryFile() as err:
            proc=subprocess.Popen([self.exe,*self.selector,'exec-out',f'tail -c +{offset+1} {path}'],stdout=out,stderr=err,**automatic.options());start=time.monotonic()
            try:
                while proc.poll() is None:
                    E.check(cancel)
                    if time.monotonic()-start>7200 or dst.stat().st_size>size:raise IOError('Transferencia excedió límites')
                    time.sleep(.1)
                E.check(cancel)
                if proc.returncode or dst.stat().st_size!=size:raise IOError('Transferencia parcial o incompatible con tail')
                os.fsync(out.fileno())
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    def capabilities(self,cancel=None):
        self.check_device();props={};issues=[]
        for key in ('ro.product.manufacturer','ro.product.model','ro.build.version.release','ro.build.version.sdk','ro.build.version.security_patch'):
            try:props[key]=self.shell('getprop '+key,cancel,10,4096).decode('utf-8','replace').strip()
            except (OSError,ValueError) as exc:issues.append(str(exc))
        tools={}
        for tool in ('find','stat','sha256sum','head','tail'):
            try:self.shell('command -v '+tool,cancel,10,4096);tools[tool]=True
            except (OSError,ValueError):tools[tool]=False
        try:self.shell('test -d /sdcard/ && test -r /sdcard/',cancel,10,4096);shared=True
        except (OSError,ValueError):shared=False
        self.check_device()
        return {'identidad':self.identity,'propiedades':props,'herramientas_disponibles':tools,'almacenamiento_compartido_legible':shared,'reanudacion_por_bytes_posible':all(tools[x] for x in ('head','tail','sha256sum')) and shared,'alcance':'Diagnóstico no invasivo; no demuestra acceso a datos privados, MTP ni particiones.','incidencias':issues}

def checkpoint_path(out):return Path(out)/'adquisicion'/'progreso.sqlite'

def run(adapter,output,profile='acquire',*,authorized=False,log=print,cancel=None,progress=lambda done,total,byte,totalbyte:None):
    if not authorized:raise PermissionError('Se requiere autorización expresa')
    if profile not in FILTERS:raise ValueError('Categoría incompatible')
    output=projects.no_links(output)
    if isinstance(adapter,Folder):E.separate(adapter.root,output)
    case=output/'adquisicion';projects.no_links(case);case.mkdir(exist_ok=True)
    folder=case/'evidencia';stage=case/'temporal';folder.mkdir(exist_ok=True);stage.mkdir(exist_ok=True)
    for p in (folder,stage,case/'progreso.sqlite',case/'caso.json',case/'perfil.json',case/'manifiesto_perfil.csv',case/'IMPORTAR_EN_AUTOPSY.txt'):projects.no_links(p)
    if not (case/'caso.json').exists():E.jsonwrite(case/'caso.json',{'version':E.VERSION,'modo':'adquisicion_reanudable','origen':adapter.identity,'inicio_utc':E.utc(),'estado':'en_proceso'})
    db=case/'progreso.sqlite'; status='completo'; errors=[]
    with closing(sqlite3.connect(db)) as c:
        c.row_factory=sqlite3.Row;c.execute('PRAGMA synchronous=FULL');c.execute('PRAGMA journal_mode=DELETE');c.executescript('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, name TEXT UNIQUE, size INTEGER,mtime INTEGER,digest TEXT,state TEXT NOT NULL DEFAULT "pendiente",error TEXT);')
        marker=json.dumps({'identity':adapter.identity,'profile':profile},sort_keys=True)
        old=c.execute('SELECT value FROM metadata WHERE key="source"').fetchone()
        if old and old[0]!=marker:raise ValueError('El origen o categoría no coincide con el punto de control.')
        try:
            if not old:
                log('Inventario y estimación de espacio (solo archivos accesibles).'); names=adapter.names(cancel)
                if len(names)>MAX_FILES:raise ValueError('El inventario excede el límite de archivos; usa un paquete más pequeño.')
                seen=set(); entries=[]; omitted=[]
                for name in sorted(names):
                    E.check(cancel)
                    try:
                        p=valid_rel(name); key=p.as_posix().casefold()
                        if key in seen:raise ValueError('Colisión de nombres en Windows')
                        seen.add(key)
                        if FILTERS[profile] is not None and advanced.category(p)[0] not in FILTERS[profile]:continue
                        size,mtime=adapter.stat(name,cancel); entries.append((name,size,mtime))
                    except ValueError as exc:omitted.append({'archivo':name,'error':str(exc)})
                with c:
                    c.executemany('INSERT INTO files(name,size,mtime) VALUES(?,?,?)',entries)
                    c.executemany('INSERT INTO metadata VALUES(?,?)',[('source',marker),('omitted',json.dumps(omitted,ensure_ascii=False))])
            omitted=json.loads(c.execute('SELECT value FROM metadata WHERE key="omitted"').fetchone()[0]);errors.extend(omitted)
            entries=c.execute('SELECT * FROM files ORDER BY id').fetchall();total=len(entries);totalbyte=sum(r['size'] for r in entries)
            log(f'Archivos seleccionados: {total}; tamaño previsto: {totalbyte:,} bytes. Selección USB por extensión, no recuperación de eliminados.')
            progress(0,total,0,totalbyte)
            needed=0
            for r in entries:
                if r['state']=='verificado':continue
                part=projects.no_links(stage/(str(r['id'])+'.part'))
                credit=min(r['size'],part.stat().st_size) if r['digest'] and part.exists() and profiles.plain(part) else 0
                needed+=r['size']-credit
            free=shutil.disk_usage(case).free
            if needed>free:raise OSError(f'Espacio insuficiente: faltan {needed-free:,} bytes como mínimo.')
            done=0;byte=0;progress(done,total,byte,totalbyte)
            for row in entries:
                E.check(cancel);name=row['name'];dest=projects.no_links(folder/valid_rel(name));tmp=projects.no_links(stage/(str(row['id'])+'.part'))
                try:
                    # A fixed inventory is preserved. Changed source files are not silently substituted.
                    if adapter.stat(name,cancel)!=(row['size'],row['mtime']):raise IOError('El origen cambió desde el inventario; crea una nueva adquisición.')
                    source_hash=adapter.digest(name,cancel)
                    if row['digest'] and row['digest']!=source_hash:raise IOError('El SHA-256 del origen cambió; no se sustituye la copia anterior.')
                    if row['state']=='verificado' or (row['state']=='preparado' and dest.is_file()):
                        if not dest.is_file() or E.sha256(dest,cancel)!=source_hash:raise IOError('Copia previamente registrada ausente o alterada; no se sobrescribe.')
                    else:
                        if dest.exists():raise FileExistsError('Destino no registrado; no se sobrescribe.')
                        offset=0
                        if tmp.exists():
                            if not profiles.plain(tmp):raise ValueError('Temporal no regular')
                            n=tmp.stat().st_size
                            if row['digest']==source_hash and 0<n<=row['size'] and hasattr(adapter,'prefix_digest') and hasattr(adapter,'pull_from'):
                                if E.sha256(tmp,cancel)==adapter.prefix_digest(name,n,cancel):offset=n
                            if not offset:tmp.unlink() # invalid or legacy uncommitted partial only
                        if shutil.disk_usage(case).free<row['size']-offset:raise OSError('Espacio insuficiente durante la copia.')
                        # Bind a partial file to the full source hash before writing its first byte.
                        with c:c.execute('UPDATE files SET digest=? WHERE id=?',(source_hash,row['id']))
                        if offset:
                            log(f'Reanudando {name} desde byte {offset:,} (prefijo verificado).')
                            if offset<row['size']:adapter.pull_from(name,tmp,offset,row['size'],cancel)
                        else:adapter.pull(name,tmp,cancel)
                        if not profiles.plain(tmp) or tmp.stat().st_size!=row['size'] or E.sha256(tmp,cancel)!=source_hash or adapter.stat(name,cancel)!=(row['size'],row['mtime']) or adapter.digest(name,cancel)!=source_hash:raise IOError('La copia o el origen cambió durante la adquisición.')
                        # Flush only the derived staging file with a writable handle (Windows).
                        with tmp.open('r+b') as f:os.fsync(f.fileno())
                        with c:c.execute('UPDATE files SET state="preparado",digest=?,error=NULL WHERE id=?',(source_hash,row['id']))
                        dest.parent.mkdir(parents=True,exist_ok=True);projects.no_links(dest)
                        if dest.exists():raise FileExistsError('Destino ocupado')
                        tmp.rename(dest)
                    with c:c.execute('UPDATE files SET state="verificado",digest=?,error=NULL WHERE id=?',(source_hash,row['id']))
                    done+=1;byte+=row['size'];progress(done,total,byte,totalbyte)
                except E.Cancelled:raise
                except (OSError,ValueError) as exc:
                    # Stop on first error, preserving checkpoint and previous immutable results.
                    with c:c.execute('UPDATE files SET error=? WHERE id=?',(str(exc),row['id']))
                    raise
        except E.Cancelled:status='cancelado';log('Pausa/cancelación. Se conservan los archivos verificados.')
        except Exception as exc:status='parcial';errors.append({'error':str(exc)});log('Adquisición interrumpida: '+str(exc))
        if status=='completo' and errors:status='parcial'
        rows=[]
        for r in c.execute('SELECT * FROM files WHERE state="verificado" ORDER BY id'):
            p=folder/valid_rel(r['name']);cat=advanced.category(p)[0] if profile!='acquire' else 'sin_analizar'
            if not p.is_file():status='parcial';continue
            rows.append({'ruta_origen':r['name'],'archivo':p.relative_to(case).as_posix(),'categoria':cat,'procedencia':'copia_logica_verificada' if adapter.identity['kind']=='usb' else 'copia_local_verificada','bytes':r['size'],'sha256':r['digest']})
        totals=c.execute('SELECT count(*),coalesce(sum(size),0) FROM files').fetchone()
        report={'archivos_previstos':totals[0],'bytes_previstos':totals[1],'perfil':profile,'origen_tipo':adapter.identity['kind'],'identidad_origen':adapter.identity,'estado':status,'archivos':rows,'errores':errors,'importar_autopsy':'evidencia' if profile=='acquire' else None,'alcance':'Inventario fijo; SHA-256 del origen y copia por archivo; no imagen física ni snapshot atómico. No incluye archivos nuevos desde el inventario. USB omite Android/data y Android/obb; requiere herramientas toybox compatibles.'}
        E.jsonwrite(case/'perfil.json',report)
        with (case/'manifiesto_perfil.csv').open('w',encoding='utf-8-sig',newline='') as f:
            fields=['ruta_origen','archivo','categoria','procedencia','bytes','sha256'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows({k:E.csv_text(v) if isinstance(v,str) else v for k,v in r.items()} for r in rows)
        if profile=='acquire':(case/'IMPORTAR_EN_AUTOPSY.txt').write_text('Autopsy > Add Data Source > Logical Files > evidencia. Es una copia lógica; consulta estado y manifiesto. No representa la memoria física ni un snapshot atómico.\n',encoding='utf-8')
        E.end_case(case,status,archivos=len(rows),errores=len(errors));return case
