"""Project recents, metadata snapshots and portable full backups. Local-only, not encrypted."""
from pathlib import Path
import hashlib,json,os,shutil,sqlite3,tempfile,uuid,zipfile,stat
from contextlib import closing
import engine as E, projects as P, profiles, acquisition_resume as A
BACKUP_EXT='.afsbackup'; MANIFEST='AFS_BACKUP_MANIFEST.json'; MAX_ENTRIES=500000

def settings_file():
    root=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.config')/'AndroidForensicSuite';root.mkdir(parents=True,exist_ok=True);return root/'recent_projects.json'

def recent(path=None):
    try:
        data=json.loads(Path(path or settings_file()).read_text(encoding='utf-8'));return [x for x in data if isinstance(x,dict) and isinstance(x.get('path'),str) and Path(x['path']).is_file()][:12]
    except (OSError,ValueError,TypeError):return []

def remember(project,path=None):
    path=Path(path or settings_file()); rows=[x for x in recent(path) if os.path.normcase(x['path'])!=os.path.normcase(str(project.file))];P.atomic_json(path,[{'name':project.info['name'],'path':str(project.file),'opened':E.utc()},*rows][:12])

def idle(project):
    with project.conn() as c:
        if c.execute("SELECT count(*) FROM runs WHERE state='en_proceso'").fetchone()[0]:raise ValueError('Hay una operación activa; cancela o espera antes del respaldo.')

def metadata_snapshot(project):
    idle(project);root=P.no_links(project.work/'respaldo_catalogo');root.mkdir(exist_ok=True);target=root/(uuid.uuid4().hex+'.sqlite')
    try:
        with project.conn() as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise IOError('No se pudo verificar la copia del catálogo.')
    except BaseException:target.unlink(missing_ok=True);raise
    # Keep the three newest successful catalog backups, never delete evidence.
    for p in sorted(root.glob('*.sqlite'),key=lambda x:x.stat().st_mtime_ns,reverse=True)[3:]:
        if len(p.stem)==32 and all(c in '0123456789abcdef' for c in p.stem) and profiles.plain(p):p.unlink()
    return target

def storage(project):
    errors=[];total=0;files=0;groups={}
    for p in profiles.walk(project.root,errors,None):
        n=p.stat().st_size;total+=n;files+=1;group=p.relative_to(project.root).parts[0];groups[group]=groups.get(group,0)+n
    return {'files':files,'bytes':total,'free':shutil.disk_usage(project.root).free,'groups':groups,'errors':errors}

def backup(project,target,cancel=None,log=print):
    idle(project);target=P.no_links(target).absolute()
    if target.suffix.lower()!=BACKUP_EXT:raise ValueError('Usa la extensión .afsbackup.')
    if project.root.resolve() in target.resolve().parents or target.exists():raise ValueError('El respaldo debe ser nuevo y estar fuera del proyecto.')
    errors=[];files=[p for p in profiles.walk(project.root,errors,cancel) if p!=project.work/'sesion.lock']
    if errors:raise ValueError('Respaldo incompleto: '+errors[0])
    if len(files)>MAX_ENTRIES:raise ValueError('Demasiados archivos para este formato.')
    tmp=target.with_name('.'+target.name+'.'+uuid.uuid4().hex+'.tmp');manifest=[];created=False
    try:
        with zipfile.ZipFile(tmp,'x',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
            created=True
            for p in files:
                E.check(cancel);rel=p.relative_to(project.root).as_posix();A.valid_rel(rel);before=p.stat();h=hashlib.sha256()
                with p.open('rb') as f,z.open(rel,'w',force_zip64=True) as out:
                    while b:=f.read(4*E.MIB):E.check(cancel);h.update(b);out.write(b)
                after=p.stat();digest=h.hexdigest()
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns) or E.sha256(p,cancel)!=digest:raise IOError('Archivo modificado durante respaldo: '+rel)
                manifest.append({'path':rel,'bytes':before.st_size,'sha256':digest})
            z.writestr(MANIFEST,json.dumps({'format':'AFS_BACKUP','version':1,'descriptor':project.file.name,'project_uuid':project.info['uuid'],'files':manifest},ensure_ascii=False))
        # Verify every stored entry before publishing the backup.
        with zipfile.ZipFile(tmp) as z:
            for r in manifest:
                E.check(cancel);h=hashlib.sha256()
                with z.open(r['path']) as f:
                    while b:=f.read(4*E.MIB):E.check(cancel);h.update(b)
                if h.hexdigest()!=r['sha256']:raise IOError('Respaldo no coincide con su manifiesto.')
        if target.exists():raise FileExistsError('El destino ya existe.')
        tmp.rename(target);log('Respaldo completo verificado.');return target
    finally:
        if created:tmp.unlink(missing_ok=True)

def restore(archive,parent,cancel=None,log=print):
    archive=P.no_links(archive);parent=P.no_links(parent);tmp=None
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist();names=[i.filename for i in infos]
        if len(infos)>MAX_ENTRIES+1 or len(names)!=len(set(n.casefold() for n in names)) or MANIFEST not in names:raise ValueError('Respaldo inválido o duplicado.')
        if z.getinfo(MANIFEST).file_size>128*E.MIB:raise ValueError('Manifiesto demasiado grande.')
        manifest=json.loads(z.read(MANIFEST));rows=manifest['files'];descriptor=manifest['descriptor']
        if manifest.get('format')!='AFS_BACKUP' or manifest.get('version')!=1 or Path(descriptor).name!=descriptor or not descriptor.endswith(P.EXT):raise ValueError('Formato incompatible.')
        if len(rows)!=len(names)-1 or {r['path'] for r in rows}!=set(names)-{MANIFEST} or len({r['path'] for r in rows})!=len(rows):raise ValueError('Manifiesto incompleto.')
        expected=0
        for r in rows:
            A.valid_rel(r['path']);i=z.getinfo(r['path']);mode=i.external_attr>>16
            if i.is_dir() or stat.S_ISLNK(mode) or i.file_size!=r['bytes'] or i.file_size<0:raise ValueError('Entrada incompatible.')
            expected+=i.file_size
        if expected>shutil.disk_usage(parent).free:raise OSError('Espacio insuficiente para restaurar.')
        root=parent/P.safe_name(Path(descriptor).stem)
        if root.exists():raise FileExistsError('Ya existe una carpeta con ese nombre. Selecciona otro destino.')
        tmp=Path(tempfile.mkdtemp(prefix='.afs_restore_',dir=parent))
        try:
            for r in rows:
                E.check(cancel);p=tmp/A.valid_rel(r['path']);p.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256()
                with z.open(r['path']) as f,p.open('xb') as g:
                    while b:=f.read(4*E.MIB):E.check(cancel);h.update(b);g.write(b)
                if h.hexdigest()!=r['sha256']:raise IOError('Hash incorrecto: '+r['path'])
            # Restore empty required directories; the session lock is not part of the archive.
            (tmp/'.afs_workspace'/'operaciones').mkdir(parents=True,exist_ok=True);(tmp/'Exportaciones').mkdir(exist_ok=True)
            p=P.Project(tmp/descriptor)
            try:
                if p.info['uuid']!=manifest['project_uuid']:raise ValueError('Identidad de proyecto incorrecta.')
            finally:p.close()
            E.check(cancel)
            if root.exists():raise FileExistsError('Destino ocupado.')
            tmp.rename(root);log('Proyecto restaurado y verificado.');return root/descriptor
        finally:
            if tmp.exists():shutil.rmtree(tmp)

def clean_staging(project):
    """Only known transient staging files from inactive resumable acquisitions."""
    idle(project);removed=0;size=0
    for r in project.runs():
        if r['mode']!='usbresume' or r['state'] not in ('interrumpido','cancelado','parcial','error'):continue
        rid=r['id']
        if len(rid)!=32 or any(c not in '0123456789abcdef' for c in rid):continue
        case=P.no_links(project.work/'operaciones'/P.safe_name(r['profile'] or r['mode'])/rid/'adquisicion');db=P.no_links(case/'progreso.sqlite')
        if not db.is_file():continue
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
            for (fid,) in c.execute("SELECT id FROM files WHERE state IN ('pendiente','preparado')"):
                p=P.no_links(case/'temporal'/f'{int(fid)}.part')
                if p.is_file() and profiles.plain(p):n=p.stat().st_size;p.unlink();removed+=1;size+=n
    return {'files':removed,'bytes':size}
