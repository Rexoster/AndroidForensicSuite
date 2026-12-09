"""Persistent, local project catalog. Only explicit export publishes candidate files."""
from pathlib import Path
from contextlib import contextmanager
import hashlib, json, os, re, sqlite3, stat, uuid, shutil
import engine as E
import evidence, profiles

EXT='.afsproj'; FORMAT='AFS_PROJECT'; SCHEMA=1
CATS={'imagen':'Fotografias','video':'Videos','audio':'Audio','documento':'Documentos','base_datos':'Bases_de_datos','imagen_RAW':'Imagenes_forenses','imagen_EWF':'Imagenes_forenses','sin_analizar':'Adquisicion','otro':'Otros'}
TYPES={**dict.fromkeys(('jpg','png','gif','webp','jpeg','bmp','tiff','heic'),'imagen'),**dict.fromkeys(('mp4','avi','mkv','webm','mov','3gp'),'video'),'wav':'audio','pdf':'documento','zip':'documento','sqlite':'base_datos'}

def safe_name(value):
    n=str(value).strip(); n=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',n).strip(' .')[:100].rstrip(' .')
    if not n or n.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}: raise ValueError('Nombre vacío o reservado por Windows.')
    return n

def no_links(p):
    p=Path(p).absolute()
    for q in (*reversed(p.parents),p):
        if not q.exists() and not q.is_symlink(): continue
        s=q.lstat()
        if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400: raise ValueError('No se admiten enlaces o puntos de reanálisis en el proyecto o destino.')
    # Canonicalize only after rejecting links and reparse points. Windows
    # may spell the same directory using an 8.3 alias (e.g. RUNNER~1).
    return p.resolve(strict=False)

def atomic_json(path,obj):
    tmp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf-8') as f:
            json.dump(obj,f,ensure_ascii=False,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)

class Project:
    def __init__(self, descriptor):
        self.file=no_links(descriptor); self.root=self.file.parent; self.work=self.root/'.afs_workspace'; self.db=self.work/'catalogo.sqlite'; self.lock=None
        if self.file.suffix.lower()!=EXT or not self.file.is_file() or self.file.stat().st_size>65536: raise ValueError('Archivo de proyecto inválido.')
        self.info=json.loads(self.file.read_text(encoding='utf-8'))
        if self.info.get('format')!=FORMAT or self.info.get('schema')!=SCHEMA: raise ValueError('Formato o versión de proyecto incompatible.')
        for q in (self.work,self.db,self.work/'operaciones',self.root/'Exportaciones',self.work/'sesion.lock'): no_links(q)
        if not self.db.is_file() or not (self.work/'operaciones').is_dir(): raise ValueError('Proyecto incompleto. Conserva toda su carpeta, no solo el descriptor.')
        self.acquire_lock()
        try:
            with self.conn() as c:
                if c.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise ValueError('Catálogo dañado.')
                if c.execute('select value from metadata where key="uuid"').fetchone()[0]!=self.info['uuid']: raise ValueError('Catálogo de otro proyecto.')
                c.execute("update runs set state='interrumpido', ended=? where state='en_proceso'",(E.utc(),))
        except BaseException: self.close(); raise
    @classmethod
    def create(cls,parent,name,description=''):
        name=str(name).strip(); folder=safe_name(name); root=no_links(parent)/folder
        root.mkdir(parents=False,exist_ok=False)
        try:
            work=root/'.afs_workspace'; work.mkdir(); (work/'operaciones').mkdir(); (root/'Exportaciones').mkdir()
            uid=uuid.uuid4().hex; db=work/'catalogo.sqlite'; c=sqlite3.connect(db)
            try:
                c.executescript('''CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE runs(id TEXT PRIMARY KEY,mode TEXT,profile TEXT,source TEXT,settings TEXT,state TEXT,started TEXT,ended TEXT,case_path TEXT,error TEXT,last_event TEXT);
                CREATE TABLE items(id INTEGER PRIMARY KEY,run_id TEXT REFERENCES runs(id),path TEXT,name TEXT,category TEXT,origin TEXT,method TEXT,size INTEGER,sha256 TEXT,exportable INTEGER,export_count INTEGER DEFAULT 0,preview_state TEXT DEFAULT "sin_revisar",UNIQUE(run_id,path));
                CREATE INDEX item_category ON items(category,id); CREATE TABLE events(id INTEGER PRIMARY KEY,run_id TEXT,created TEXT,message TEXT); CREATE TABLE exports(id INTEGER PRIMARY KEY,item_id INTEGER,destination TEXT,sha256 TEXT,created TEXT);''')
                c.execute('insert into metadata values(?,?)',('uuid',uid)); c.commit()
            finally:c.close()
            descriptor=root/(folder+EXT); atomic_json(descriptor,{'format':FORMAT,'schema':SCHEMA,'uuid':uid,'name':name,'description':str(description)[:4000],'created':E.utc()})
            if os.name=='nt':
                try:
                    import ctypes
                    k=ctypes.windll.kernel32; attrs=k.GetFileAttributesW(str(work)); k.SetFileAttributesW(str(work),attrs|2)
                except Exception: pass # convenience only, not a security boundary
            return cls(descriptor)
        except BaseException:
            # Remove only the new, empty-of-user-data tree created by this call.
            shutil.rmtree(root,ignore_errors=True); raise
    def acquire_lock(self):
        f=(self.work/'sesion.lock').open('a+b')
        try:
            if f.seek(0,2)==0: f.write(b'0'); f.flush()
            f.seek(0)
            if os.name=='nt':
                import msvcrt; msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl; fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc: f.close(); raise ValueError('El proyecto ya está abierto en otra sesión.') from exc
        self.lock=f
    def close(self):
        if self.lock: self.lock.close(); self.lock=None
    @contextmanager
    def conn(self):
        if not self.lock: raise ValueError('Proyecto cerrado.')
        no_links(self.db); c=sqlite3.connect(self.db,timeout=15); c.row_factory=sqlite3.Row
        try:
            with c: yield c
        finally:c.close()
    def begin(self,mode,profile,source,settings=None):
        rid=uuid.uuid4().hex; group=safe_name(profile or mode); path=self.work/'operaciones'/group/rid
        no_links(path); path.mkdir(parents=True,exist_ok=False)
        with self.conn() as c:c.execute('insert into runs values(?,?,?,?,?,?,?,?,?,?,?)',(rid,mode,profile,str(source),json.dumps(settings or {},ensure_ascii=False),'en_proceso',E.utc(),None,None,None,'Preparando'))
        return rid,path
    def resume_acquisition(self,rid):
        """Reopen only the recorded acquisition and never overwrite its earlier evidence."""
        if not re.fullmatch('[0-9a-f]{32}',rid):raise ValueError('Operación inválida.')
        with self.conn() as c:
            row=c.execute('select * from runs where id=?',(rid,)).fetchone()
            if not row or row['mode']!='usbresume' or row['state'] not in ('interrumpido','cancelado','parcial','error'):raise ValueError('Operación no reanudable.')
            path=no_links(self.work/'operaciones'/safe_name(row['profile'] or row['mode'])/rid)
            if not path.is_dir():raise ValueError('No existe la carpeta de la operación.')
            c.execute("update runs set state='en_proceso',ended=NULL,error=NULL,last_event='Reanudando' where id=?",(rid,))
        return path

    def resume_scan(self,rid):
        if not re.fullmatch('[0-9a-f]{32}',rid):raise ValueError('Operación inválida.')
        with self.conn() as c:
            row=c.execute('SELECT * FROM runs WHERE id=?',(rid,)).fetchone()
            if not row or (row['mode'] not in ('raw','split','profiles','ewf','extscan','f2fsscan','sqlitelab')) or (row['state'] not in ('interrumpido','cancelado','error') and not (row['mode']=='sqlitelab' and row['state']=='parcial')):raise ValueError('Escaneo no reanudable.')
            path=no_links(self.work/'operaciones'/safe_name(row['profile'] or row['mode'])/rid)
            checkpoint={'sqlitelab':('sqlite_checkpoint','progreso.json'),'ewf':('ewf_checkpoint','progreso.json'),'extscan':('inventory_checkpoint','progreso.sqlite'),'f2fsscan':('inventory_checkpoint','progreso.sqlite')}.get(row['mode'],('raw_checkpoint','progreso.sqlite'))
            if not no_links(path.joinpath(*checkpoint)).is_file():raise ValueError('Este escaneo no tiene un punto de control compatible.')
            c.execute("UPDATE runs SET state='en_proceso',ended=NULL,error=NULL,last_event='Reanudando escaneo' WHERE id=?",(rid,))
        return path

    def log(self,rid,text):
        with self.conn() as c:
            msg=str(text)[-2000:];c.execute('update runs set last_event=? where id=?',(msg,rid));c.execute('insert into events(run_id,created,message) values(?,?,?)',(rid,E.utc(),msg))
    def finish(self,rid,case):
        case=no_links(case).resolve(); work=self.work.resolve()
        if work not in case.parents: raise ValueError('Resultado fuera del proyecto.')
        # Bind the result to this operation, not any other case in the workspace.
        with self.conn() as c: run=c.execute('select * from runs where id=?',(rid,)).fetchone()
        if not run or run['state']!='en_proceso' or len(case.relative_to(work).parts)<4 or case.relative_to(work).parts[2]!=rid: raise ValueError('Resultado de una operación distinta.')
        meta=json.loads(evidence.local_file(case,'caso.json').read_text(encoding='utf-8')); state=meta['estado']; rows=self.collect(case)
        with self.conn() as c:
            for row in rows:
                p=evidence.local_file(case,row['archivo']); category=TYPES.get(row.get('categoria'),row.get('categoria')) or 'otro'
                if category not in CATS: category='imagen_RAW' if p.suffix.lower() in ('.raw','.dd','.img') else 'otro'
                digest=row.get('sha256'); size=p.stat().st_size
                if not digest or not re.fullmatch('[0-9a-f]{64}',digest) or size!=int(row.get('bytes',size)): continue
                c.execute('insert or ignore into items(run_id,path,name,category,origin,method,size,sha256,exportable) values(?,?,?,?,?,?,?,?,?)',(rid,p.relative_to(work).as_posix(),p.name,category,row.get('ruta_origen',''),row.get('procedencia','derivado'),size,digest,int(state not in ('error','origen_modificado','en_proceso'))))
            if state in ('error','origen_modificado','en_proceso') or (case.name in ('raw_checkpoint','sqlite_checkpoint','ewf_checkpoint','inventory_checkpoint') and state=='cancelado'):c.execute('UPDATE items SET exportable=0 WHERE run_id=?',(rid,))
            elif (state in ('completo','parcial_limite') and case.name=='raw_checkpoint') or (state in ('completo','parcial') and case.name=='sqlite_checkpoint'):c.execute('UPDATE items SET exportable=1 WHERE run_id=?',(rid,))
            c.execute('update runs set state=?,ended=?,case_path=?,last_event=? where id=?',(state,E.utc(),case.relative_to(work).as_posix(),state,rid))
        return case
    def fail(self,rid,exc):
        with self.conn() as c:c.execute('update runs set state=?,ended=?,error=? where id=?',('cancelado' if isinstance(exc,E.Cancelled) else 'error',E.utc(),str(exc),rid))
    def collect(self,case):
        import csv
        rows=[]
        if (case/'perfil.json').is_file():
            r=json.loads(evidence.local_file(case,'perfil.json').read_text(encoding='utf-8'))
            for row in r['archivos']:
                # SQLite report may point to a directory; index the actual derived database below.
                try:evidence.local_file(case,row['archivo'])
                except (OSError,ValueError):continue
                rows.append(row)
            if r.get('importar_autopsy') and r['importar_autopsy']!='evidencia':
                try:
                    p=evidence.local_file(case,r['importar_autopsy']); rows.append({'archivo':r['importar_autopsy'],'categoria':'imagen_RAW','procedencia':'imagen_expandida','sha256':E.sha256(p),'bytes':p.stat().st_size})
                except (ValueError,OSError):pass
        elif (case/'hallazgos.csv').is_file():
            with evidence.local_file(case,'hallazgos.csv').open(encoding='utf-8-sig',newline='') as f:
                rows.extend({'archivo':r['archivo'],'categoria':r['tipo'],'ruta_origen':r['offset_hex'],'procedencia':'candidato_por_firma','bytes':int(r['bytes']),'sha256':r['sha256']} for r in csv.DictReader(f))
        for report_name,key in [('ext4_inodo.json',None),('recuperacion_ext4_lote.json','exportados')]:
            if (case/report_name).is_file():
                r=json.loads(evidence.local_file(case,report_name).read_text(encoding='utf-8')); candidates=r.get(key,[]) if key else [r]
                for x in candidates:
                    if not x.get('archivo') or not x.get('sha256'):continue
                    p=evidence.local_file(case,x['archivo']); cat,_=profiles.category(p)
                    rows.append({'archivo':x['archivo'],'categoria':cat,'ruta_origen':'Inodo '+str(x.get('inodo','')),'procedencia':x.get('estado','candidato_EXT4'),'sha256':x['sha256'],'bytes':p.stat().st_size})
        if not (case/'perfil.json').is_file():
            for manifest in case.rglob('hallazgos.csv'):
                if manifest.parent==case:continue
                try:
                    child=manifest.parent; meta=json.loads(evidence.local_file(child,'caso.json').read_text(encoding='utf-8'))
                    if meta.get('estado') in ('error','origen_modificado','en_proceso'):continue
                    with evidence.local_file(case,manifest.relative_to(case)).open(encoding='utf-8-sig',newline='') as f:
                        for r in csv.DictReader(f):rows.append({'archivo':str(child.relative_to(case)/r['archivo']),'categoria':r['tipo'],'ruta_origen':r['offset_hex'],'procedencia':'candidato_por_firma','bytes':int(r['bytes']),'sha256':r['sha256']})
                except (OSError,ValueError,KeyError):continue
            if (case/'copia').is_dir():
                errors=[]
                for p in profiles.walk(case/'copia',errors,None):
                    cat,method=profiles.category(p);rows.append({'archivo':str(p.relative_to(case)),'categoria':cat,'ruta_origen':str(p.relative_to(case/'copia')),'procedencia':'copia_logica_'+method,'sha256':E.sha256(p),'bytes':p.stat().st_size})
            for name,cat in [('imagen.raw','imagen_RAW'),('expandida.raw','imagen_RAW'),('reconstruido.bin','otro'),('ensamblado.mp4','video'),('video_rescatado.mp4','video')]:
                if (case/name).is_file():
                    p=evidence.local_file(case,name);rows.append({'archivo':name,'categoria':cat,'procedencia':'derivado_del_motor','sha256':E.sha256(p),'bytes':p.stat().st_size})
        # Known SQLite validated derivatives, not arbitrary reports or SQL scripts.
        for p in case.rglob('base_validada.db'):
            try:
                rel=p.relative_to(case).as_posix(); p=evidence.local_file(case,rel)
                report=json.loads(evidence.local_file(case,(p.parent/'laboratorio_sqlite.json').relative_to(case)).read_text(encoding='utf-8'))
                if report.get('backup',{}).get('estado')=='validado' and report.get('original_intacto'):
                    rows.append({'archivo':rel,'categoria':'base_datos','procedencia':'base_SQLite_validada','bytes':p.stat().st_size,'sha256':E.sha256(p)})
            except (OSError,ValueError):continue
        return rows
    def events(self,rid):
        with self.conn() as c:return [dict(r) for r in c.execute('select created,message from events where run_id=? order by id desc limit 500',(rid,))]
    def runs(self):
        with self.conn() as c:return [dict(r) for r in c.execute('select * from runs order by started desc,id desc')]
    def list_items(self,category='todos',query='',offset=0,limit=200,extension=''):
        if not 1<=limit<=500 or offset<0:raise ValueError('Paginación inválida.')
        q='%'+str(query).replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        with self.conn() as c:return [dict(r) for r in c.execute("select * from items where (?='todos' or category=?) and (name like ? escape '\\' or origin like ? escape '\\') and (?='' or lower(name) like ?) order by id limit ? offset ?",(category,category,q,q,extension,'%.'+extension.lower().lstrip('.'),limit,offset))]
    def reviewed(self,itemid,state):
        if state not in ('previsualizado','no_decodificable','sin_visor'):raise ValueError('Estado inválido.')
        with self.conn() as c:c.execute('update items set preview_state=? where id=?',(state,itemid))
    def item(self,itemid):
        with self.conn() as c:r=c.execute('select * from items where id=?',(int(itemid),)).fetchone()
        if not r:raise ValueError('Candidato inexistente.')
        return dict(r)
    def path(self,itemid):
        r=self.item(itemid); p=evidence.local_file(self.work,r['path'])
        if p.stat().st_size!=r['size']:raise ValueError('El tamaño del candidato cambió.')
        return p
    def export(self,itemid,destination=None,cancel=None):
        r=self.item(itemid); p=self.path(itemid)
        if not r['exportable']:raise ValueError('Operación no confiable; no se permite exportar este candidato.')
        if E.sha256(p,cancel)!=r['sha256']:raise ValueError('El candidato cambió desde su registro.')
        root=no_links(destination or self.root/'Exportaciones').resolve()
        if root==self.work.resolve() or self.work.resolve() in root.parents:raise ValueError('No se puede exportar al espacio interno.')
        with self.conn() as c: run=c.execute('select source,settings from runs where id=?',(r['run_id'],)).fetchone()
        settings=json.loads(run['settings']); original=Path(run['source'])
        if settings.get('kind')=='folder' or original.is_dir():
            original=original.resolve()
            if root==original or original in root.parents:raise ValueError('No se puede exportar dentro del origen.')
        group=no_links(root/CATS[r['category']]); group.mkdir(parents=True,exist_ok=True)
        name=safe_name(p.stem)[:75]+p.suffix[:16]; target=group/f'{r["id"]:08d}_{name}'
        if target.exists():raise FileExistsError('Ya existe la exportación; el programa no sobrescribe archivos.')
        info=profiles.copy_checked(p,target,cancel)
        if info['sha256']!=r['sha256']:target.unlink(missing_ok=True);raise IOError('Hash de exportación incorrecto.')
        with self.conn() as c:
            c.execute('insert into exports(item_id,destination,sha256,created) values(?,?,?,?)',(itemid,str(target),info['sha256'],E.utc())); c.execute('update items set export_count=export_count+1 where id=?',(itemid,))
        return target

    def export_acquisition(self,rid,destination=None,cancel=None):
        with self.conn() as c:run=c.execute('select * from runs where id=?',(rid,)).fetchone();rows=[dict(r) for r in c.execute('select * from items where run_id=?',(rid,))]
        if not run or run['profile']!='acquire' or run['state'] not in ('completo','parcial') or not run['case_path']:raise ValueError('Selecciona una adquisición completa o parcial registrada.')
        case=no_links(self.work/run['case_path']);root=no_links(destination or self.root/'Exportaciones').resolve()
        if root==self.work.resolve() or self.work.resolve() in root.parents:raise ValueError('Destino interno no permitido.')
        original=Path(run['source']);settings=json.loads(run['settings'])
        if settings.get('kind')=='folder' and (root==original.resolve() or original.resolve() in root.parents):raise ValueError('No se puede exportar dentro del origen.')
        target=no_links(root/'Adquisiciones'/rid);target.parent.mkdir(parents=True,exist_ok=True)
        target.mkdir(exist_ok=False)
        try:
            for row in rows:
                E.check(cancel);p=self.path(row['id']);rel=p.relative_to(case);d=target/rel
                if not row['exportable'] or E.sha256(p,cancel)!=row['sha256']:raise ValueError('Una evidencia no coincide con su registro.')
                info=profiles.copy_checked(p,d,cancel)
                if info['sha256']!=row['sha256']:raise ValueError('Hash de exportación incorrecto.')
            for name in ('perfil.json','manifiesto_perfil.csv','IMPORTAR_EN_AUTOPSY.txt','caso.json'):
                p=evidence.local_file(case,name);profiles.copy_checked(p,target/name,cancel)
            with self.conn() as c:
                for row in rows:
                    c.execute('insert into exports(item_id,destination,sha256,created) values(?,?,?,?)',(row['id'],str(target/(self.work/row['path']).relative_to(case)),row['sha256'],E.utc()));c.execute('update items set export_count=export_count+1 where id=?',(row['id'],))
            return target
        except BaseException:
            # Only this newly-created export tree is rolled back; the project and source are untouched.
            shutil.rmtree(target,ignore_errors=True);raise
