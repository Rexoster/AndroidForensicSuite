"""Signed side-by-side Windows runtime updates. Never touches evidence or tools."""
import base64, hashlib, json, os, re, shutil, stat, subprocess, sys, tempfile, urllib.request, urllib.parse, zipfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import updater

FORMAT='AFS-RUNTIME-1'; MANIFEST='afs-manifest.json'; EXE='AndroidForensicSuite.exe'
MAX_SIZE=1024**3; MAX_FILES=20000; MAX_META=8*1024**2
HOSTS={'github.com','release-assets.githubusercontent.com','objects.githubusercontent.com','github-releases.githubusercontent.com'}
RESERVED={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}

def version(v):
    if not isinstance(v,str) or not re.fullmatch(r'(?:0|[1-9]\d{0,3})\.(?:0|[1-9]\d{0,3})\.(?:0|[1-9]\d{0,3})',v):raise ValueError('Versión inválida')
    return tuple(map(int,v.split('.')))

def repo_name(s):
    if not isinstance(s,str) or not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+',s) or s.split('/')[1] in ('.','..'):raise ValueError('Repositorio inválido')
    return s

def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')

def no_duplicates(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('Clave JSON duplicada')
        d[k]=v
    return d

def parse(raw):
    if len(raw)>MAX_META:raise ValueError('Manifiesto excesivo')
    return json.loads(raw,object_pairs_hook=no_duplicates)

def valid_path(n):
    return isinstance(n,str) and 0<len(n)<=220 and all(re.fullmatch(r'[A-Za-z0-9_.+ @()\-]+',p) and p not in ('.','..') and not p.endswith((' ','.')) and p.split('.')[0].rstrip(' ').upper() not in RESERVED for p in n.split('/')) and (n==EXE or n.startswith('_internal/'))

def verified(raw,key,repo):
    obj=parse(raw); m=obj['manifest']; sig=base64.b64decode(obj['signature'],validate=True)
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(sig,canonical(m))
    if set(m)!={'format','repository','version','files','base'} or m['format']!=FORMAT or m['repository']!=repo_name(repo):raise ValueError('Identidad de lanzamiento incorrecta')
    v=version(m['version']); f=m['files']; base=m['base']
    if base is not None and version(base)>=v:raise ValueError('Base inválida')
    if not isinstance(f,dict) or EXE not in f or not 0<len(f)<=MAX_FILES or len({n.casefold() for n in f})!=len(f):raise ValueError('Inventario inválido')
    total=0
    for n,item in f.items():
        if not valid_path(n) or not isinstance(item,dict) or set(item)!={'size','sha256'} or type(item['size']) is not int or not 0<=item['size']<=MAX_SIZE or not re.fullmatch('[a-f0-9]{64}',item['sha256']):raise ValueError('Archivo inválido: '+n)
        total+=item['size']
    if total>MAX_SIZE:raise ValueError('Runtime excesivo')
    # Refuse file/directory collisions, including on case-insensitive Windows.
    folded={n.casefold() for n in f}
    if any('/'.join(n.split('/')[:i]).casefold() in folded for n in f for i in range(1,len(n.split('/')))):raise ValueError('Colisión de rutas')
    return m

def clean_path(p):
    for q in (p,*p.parents):
        if not updater.plain(q):raise ValueError('Enlace o punto de reanálisis: '+str(q))
    return p

def tree(root):
    clean_path(root); out={}
    for folder,dirs,files in os.walk(root,followlinks=False):
        for name in dirs:clean_path(Path(folder)/name)
        for name in files:
            p=clean_path(Path(folder)/name); n=p.relative_to(root).as_posix()
            if not p.is_file():raise ValueError('Archivo no regular')
            if n==MANIFEST:continue
            if not valid_path(n):raise ValueError('Archivo ajeno al runtime: '+n)
            out[n]={'size':p.stat().st_size,'sha256':updater.sha(p)}
    return out

def validate_runtime(root,key,repo):
    manifest=clean_path(root/MANIFEST)
    if manifest.stat().st_size>MAX_META:raise ValueError('Manifiesto excesivo')
    raw=manifest.read_bytes(); m=verified(raw,key,repo)
    if tree(root)!=m['files']:raise ValueError('Runtime alterado o incompleto')
    return m

def url_check(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or u.hostname not in HOSTS or u.username or u.password or u.port not in (None,443):raise ValueError('Destino de descarga no autorizado')
    return url

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return super().redirect_request(req,fp,code,msg,headers,url_check(newurl))

def download(url,dest,limit):
    opener=urllib.request.build_opener(Redirect())
    with opener.open(urllib.request.Request(url_check(url),headers={'User-Agent':'AFS-Runtime-Update/1'}),timeout=30) as r, dest.open('xb') as f:
        url_check(r.geturl()); count=0
        while True:
            b=r.read(1024*1024)
            if not b:break
            count+=len(b)
            if count>limit:raise ValueError('Descarga demasiado grande')
            f.write(b)

def latest(repo,key):
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/MANIFEST;download(f'https://github.com/{repo_name(repo)}/releases/latest/download/{MANIFEST}',p,MAX_META);raw=p.read_bytes()
    return raw,verified(raw,key,repo)

def package_name(m,old=None):
    v=m['version']; version(v)
    if old and m['base']==old:return f'afs-patch-{old}-to-{v}.zip'
    return f'afs-full-{v}.zip'

def extract_stage(package,raw,key,repo,stage,base=None):
    m=verified(raw,key,repo); old=validate_runtime(base,key,repo) if base else None
    if old and m['base']!=old['version']:raise ValueError('Parche para otra versión')
    needed={n for n,x in m['files'].items() if not old or old['files'].get(n)!=x}
    with zipfile.ZipFile(package) as z:
        infos=z.infolist(); names=[i.filename for i in infos]
        if len(names)>MAX_FILES or len(names)!=len(set(n.casefold() for n in names)) or set(names)!=needed:raise ValueError('Contenido del parche no coincide')
        for i in infos:
            if i.is_dir() or i.flag_bits&1 or stat.S_ISLNK(i.external_attr>>16) or i.file_size!=m['files'][i.filename]['size']:raise ValueError('Entrada ZIP inválida')
        for n,x in m['files'].items():
            dest=clean_path(stage/n);dest.parent.mkdir(parents=True,exist_ok=True)
            if n in needed:
                with z.open(n) as inp,dest.open('xb') as out:
                    count=0
                    while (b:=inp.read(1024*1024)):
                        count+=len(b)
                        if count>x['size']:raise ValueError('Tamaño no válido')
                        out.write(b)
            else:shutil.copyfile(clean_path(base/n),dest)
            if dest.stat().st_size!=x['size'] or updater.sha(dest)!=x['sha256']:raise ValueError('Hash incorrecto: '+n)
    (stage/MANIFEST).write_bytes(raw);validate_runtime(stage,key,repo)
    return m

def layout(exe=None):
    p=Path(exe or sys.executable).absolute().parent
    if p.parent.name=='versions' and p.name.startswith('v') and (p/MANIFEST).is_file():return clean_path(p.parent.parent)
    return None

def state(root):
    p=clean_path(root/'active.json')
    if p.stat().st_size>4096:raise ValueError('Estado excesivo')
    s=parse(p.read_bytes());version(s['active']);version(s['highest'])
    if s.get('previous') is not None:version(s['previous'])
    if version(s['active'])>version(s['highest']):raise ValueError('Estado inválido')
    return s

def runtime(root,v):version(v);return clean_path(root/'versions'/('v'+v))

def check_candidate(path,m):
    with tempfile.TemporaryDirectory() as tmp:
        report=Path(tmp)/'check.json'; env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'}
        subprocess.run([str(path/EXE),'--release-check',str(report),'--gui'],cwd=path,env=env,check=True,timeout=150)
        r=parse(report.read_bytes())
        if r.get('estado')!='correcto' or r.get('version')!=m['version'] or not r.get('congelado') or r.get('pruebas',{}).get('GUI')!=24:raise ValueError('Autoprueba del candidato fallida')

def prepare(root,raw,key,repo,progress=lambda s:None,fetch=download,check=check_candidate):
    m=verified(raw,key,repo);s=state(root); v=m['version']
    if version(v)<=version(s['highest']):raise ValueError('Versión antigua o ya instalada')
    old=runtime(root,s['active']);validate_runtime(old,key,repo)
    use_delta=m['base']==s['active'];dest=runtime(root,v)
    total=sum(x['size'] for x in m['files'].values())
    if shutil.disk_usage(root).free<total*2+32*1024**2:raise OSError('Espacio insuficiente para preparar y comprobar la actualización')
    if dest.exists():
        if validate_runtime(dest,key,repo)!=m:raise ValueError('Candidato existente no coincide')
        check(dest,m);return v
    with tempfile.TemporaryDirectory(prefix='.afs-stage-',dir=clean_path(root/'versions')) as td:
        t=Path(td);stage=t/'runtime';stage.mkdir();pkg=t/'package.zip'
        name=package_name(m,s['active'] if use_delta else None);progress('Descargando '+name)
        fetch(f'https://github.com/{repo_name(repo)}/releases/download/v{v}/{name}',pkg,MAX_SIZE+MAX_META)
        progress('Verificando firma y archivos del candidato');extract_stage(pkg,raw,key,repo,stage,old if use_delta else None)
        progress('Ejecutando autoprueba');check(stage,m)
        # Check again after smoke; nothing mutable belongs in the runtime directory.
        validate_runtime(stage,key,repo);os.rename(stage,dest)
    return v

def activate(root,v,key,repo):
    s=state(root);m=validate_runtime(runtime(root,v),key,repo)
    if m['version']!=v or version(v)<=version(s['highest']):raise ValueError('Activación obsoleta')
    updater.write_json(root/'active.json',{'active':v,'previous':s['active'],'highest':v})

def rollback(root,key,repo):
    s=state(root);v=s.get('previous')
    if not v or validate_runtime(runtime(root,v),key,repo)['version']!=v:raise ValueError('No hay versión anterior verificada')
    updater.write_json(root/'active.json',{'active':v,'previous':None,'highest':s['highest']})


def auto_enabled(root):
    try:
        p=clean_path(root/'update-settings.json')
        if p.stat().st_size>4096:return False
        return parse(p.read_bytes()).get('auto_download') is True
    except (OSError,ValueError,TypeError):return False

def set_auto(root,enabled):
    updater.write_json(clean_path(root/'update-settings.json'),{'auto_download':bool(enabled)})
