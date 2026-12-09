"""Explicit local setup. Download only allowlisted upstream projects; fail closed on missing digests."""
import hashlib, importlib, importlib.util, json, os, platform, re, shutil, stat, subprocess, sys, tempfile, urllib.request, urllib.parse, zipfile
from pathlib import Path
import setup_core as core

LABELS={'sqlitecli':'SQLite CLI / recuperación','adb':'ADB / Platform-Tools','photorec':'PhotoRec / TestDisk','ffprobe':'FFmpeg / FFprobe','exiftool':'ExifTool','tsk':'The Sleuth Kit','aleapp':'ALEAPP','fqlite':'FQLite headless','java':'Java 21+','pyewf':'libewf / pyewf','pillow':'Pillow (vista JPEG / WebP)'}
ARCHIVES={'tsk':'sleuthkit/sleuthkit','aleapp':'abrignoni/ALEAPP','fqlite':'pawlaszczyk/fqlite'}
MODULES={'pyewf':('pyewf','libewf-python','20260924'),'pillow':('PIL','Pillow','13.0.0')}
LIMIT=1024**3


def base_dir(): return Path(os.environ.get('LOCALAPPDATA',Path.home()))/'AndroidForensicSuite'

def candidate(key,p):
    p=Path(p)
    try:
        if not p.is_absolute() or not core.is_plain(p): return ''
        if key=='tsk':
            if p.is_file(): p=p.parent
            if all((p/(n+ext)).is_file() and core.is_plain(p/(n+ext)) for n in ('mmls','fsstat','fls') for ext in ('.exe' if os.name=='nt' or (p/'mmls.exe').exists() else '',)): return str(p.resolve())
        elif p.is_file():
            if key=='fqlite' and not re.fullmatch(r'fqlite-headless[-\w.]*\.jar',p.name,re.I): return ''
            if key=='aleapp' and p.name.lower() not in ('aleapp.exe','aleapp.py','aleapp'): return ''
            if key in core.PACKAGES and p.name.lower() not in {n.lower() for n in core.PACKAGES[key][1]}|{Path(n).stem.lower() for n in core.PACKAGES[key][1]}: return ''
            if p.suffix.lower() in ('.bat','.cmd'): return ''
            return str(p.resolve())
    except OSError: pass
    return ''


def locate_archive(key,root):
    root=Path(root)
    if not root.is_dir() or not core.is_plain(root): return ''
    for folder,dirs,files in os.walk(root,followlinks=False):
        f=Path(folder); dirs[:]=sorted(d for d in dirs if core.is_plain(f/d) and len((f/d).relative_to(root).parts)<8)
        for name in sorted(files):
            if (key=='tsk' and name.lower() in ('mmls.exe','mmls')) or (key=='aleapp' and name.lower() in ('aleapp.exe','aleapp.py','aleapp')) or (key=='fqlite' and re.fullmatch(r'fqlite-headless[-\w.]*\.jar',name,re.I)):
                if value:=candidate(key,f/name): return value
    return ''


def java_ok(path,run=subprocess.run):
    if not path: return False
    try:
        r=run([path,'-version'],capture_output=True,text=True,timeout=8,check=False)
        m=re.search(r'version\s+"(\d+)',r.stdout+'\n'+r.stderr)
        return r.returncode==0 and bool(m and int(m.group(1))>=21)
    except (OSError,subprocess.SubprocessError): return False


def locate(key,config=None,base=None):
    base=Path(base or base_dir()); config=config or {}
    if key in MODULES:
        try:
            module=importlib.import_module(MODULES[key][0])
            if key=='pyewf' and not all(callable(getattr(module,k,None)) for k in ('handle','glob')): return ''
            if key=='pillow': importlib.import_module('PIL.Image')
            return 'Módulo '+MODULES[key][0]
        except (ValueError,ImportError,OSError,RuntimeError): return ''
    if key in config and (found:=candidate(key,config[key])) and (key!='java' or java_ok(found)): return found
    if key in core.PACKAGES:
        found=core.locate(key)
        if not found:
            for n in core.PACKAGES[key][1]:
                if (p:=shutil.which(Path(n).stem)) and (found:=candidate(key,Path(p).absolute())): break
        if found and (key!='java' or java_ok(found)): return found
        if key=='java':
            roots=[Path(os.environ[v])/'Eclipse Adoptium' for v in ('ProgramFiles','ProgramFiles(x86)') if os.environ.get(v)]
            if os.environ.get('JAVA_HOME'): roots.append(Path(os.environ['JAVA_HOME']).parent)
            for root in roots:
                for p in sorted(root.glob('*/bin/java.exe'),reverse=True):
                    if candidate(key,p) and java_ok(str(p)): return str(p.resolve())
        if key=='adb':
            for var in ('ANDROID_HOME','ANDROID_SDK_ROOT'):
                if os.environ.get(var) and (p:=candidate(key,Path(os.environ[var])/'platform-tools'/'adb.exe')):return p
            local=os.environ.get('LOCALAPPDATA')
            if local and (p:=candidate(key,Path(local)/'Android'/'Sdk'/'platform-tools'/'adb.exe')):return p
        return ''
    names={'tsk':('mmls.exe','mmls'),'aleapp':('aleapp.exe','aleapp','aleapp.py'),'fqlite':()}
    for n in names[key]:
        if (p:=shutil.which(n)) and (found:=candidate(key,Path(p).absolute())): return found
    if found:=locate_archive(key,base/'tools'/key):return found
    for v in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
        if not os.environ.get(v):continue
        root=Path(os.environ[v]); roots=[root,root/'Programs'] if v=='LOCALAPPDATA' else [root]
        for r in roots:
            if r.is_dir():
                for folder in r.iterdir():
                    if folder.name.lower().replace(' ','').startswith({'tsk':'sleuthkit','aleapp':'aleapp','fqlite':'fqlite'}[key]) and (found:=locate_archive(key,folder)):return found
    return ''


def previous_config(base=None):
    base=Path(base or base_dir()); found={}
    for path in sorted(base.glob('v*/motores.json'),key=lambda p: tuple(int(x) for x in re.findall(r'\d+',p.parent.name))): found.update(core.load_config(path))
    return found


def effective_config(base=None, local=None):
    """Read shared profile settings plus the per-version configuration as fallback."""
    base=Path(base or base_dir())
    return {**previous_config(base),**core.load_config(local),**core.load_config(base/'motores.json')}


def persist_config(config,base=None):
    base=Path(base or base_dir())
    # Retain known paths for components not touched during the current installation.
    current=effective_config(base)
    current.update(config)
    core.save_config(base/'motores.json',current)
    return current


def scan(config=None,base=None):
    return {key:locate(key,config,base) for key in LABELS}


class TrustedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        from trust_review import check_url
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url):
    from trust_review import check_url
    check_url(url)
    response=urllib.request.build_opener(TrustedRedirect()).open(urllib.request.Request(url,headers={'User-Agent':'AndroidForensicSuite/0.40','Accept':'application/json, application/octet-stream'}),timeout=45)
    try: check_url(response.geturl())
    except Exception:
        response.close();raise
    return response


def read_json(url):
    with request(url) as r:
        b=r.read(8*1024**2+1)
    if len(b)>8*1024**2: raise ValueError('Metadatos demasiado grandes')
    return json.loads(b)


def asset_for(key,data,arch='x64'):
    repo=ARCHIVES[key]; assets=[]
    for a in data.get('assets',[]):
        name=a.get('name','')
        valid=(key=='tsk' and re.fullmatch(r'sleuthkit-[\d.]+-win32\.zip',name)) or (key=='aleapp' and name.lower().endswith(f'-windows-{arch}-portable.zip')) or (key=='fqlite' and re.fullmatch(r'fqlite-headless-[\d.]+\.zip',name))
        if valid: assets.append(a)
    if len(assets)!=1: raise ValueError('No existe un paquete compatible único en la publicación oficial.')
    a=assets[0]; url=a.get('browser_download_url',''); digest=a.get('digest') or ''
    if not url.startswith(f'https://github.com/{repo}/releases/download/') or not re.fullmatch(r'sha256:[a-fA-F0-9]{64}',digest) or not 0<a.get('size',0)<=LIMIT: raise ValueError('Publicación sin SHA-256 válido o tamaño permitido; no se instalará.')
    return url,digest[7:].lower(),a['size']


def download(url,digest,size,dest,log=lambda _:None):
    h=hashlib.sha256(); total=0
    with request(url) as r,open(dest,'xb') as f:
        from trust_review import check_url
        check_url(r.geturl())
        while chunk:=r.read(1024*1024):
            total+=len(chunk)
            if total>size or total>LIMIT: raise ValueError('Tamaño inesperado')
            h.update(chunk); f.write(chunk)
    if total!=size or h.hexdigest()!=digest: raise ValueError('SHA-256 o longitud incorrectos; no se instalará.')
    log('SHA-256 verificado: '+digest)


def extract_safe(archive,dest):
    dest=Path(dest); dest.mkdir(); seen=set(); total=0
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())>50000: raise ValueError('Demasiadas entradas')
        for info in z.infolist():
            name=info.filename.replace('\\','/'); parts=name.rstrip('/').split('/')
            if not parts or any(not p or p in ('.','..') or ':' in p or p.endswith((' ','.')) or re.match(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)',p) for p in parts): raise ValueError('Ruta ZIP insegura')
            mode=(info.external_attr>>16)&0xffff
            if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR): raise ValueError('Entrada ZIP no regular')
            k='/'.join(parts).casefold()
            if k in seen: raise ValueError('Ruta ZIP duplicada')
            seen.add(k); total+=info.file_size
            if total>2*LIMIT: raise ValueError('ZIP demasiado grande al expandir')
            p=dest.joinpath(*parts)
            if info.is_dir(): p.mkdir(parents=True,exist_ok=True)
            else:
                p.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,p.open('xb') as out: shutil.copyfileobj(src,out,1024*1024)


def install_archive(key,base,log):
    repo=ARCHIVES[key]; arch='arm64' if platform.machine().lower() in ('arm64','aarch64') else 'x64'
    if key=='aleapp' and platform.machine().lower() not in ('amd64','x86_64','arm64','aarch64'): raise ValueError('ALEAPP requiere Windows de 64 bits')
    data=read_json('https://api.github.com/repos/'+repo+'/releases/latest'); url,digest,size=asset_for(key,data,arch)
    parent=Path(base)/'tools'/key; parent.mkdir(parents=True,exist_ok=True); dest=parent/digest[:20]
    if dest.exists():
        if path:=locate_archive(key,dest): return path
        raise ValueError('Carpeta de instalación existente incompleta; no se sobrescribe.')
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        temp=Path(temp); log('Descargando '+url.rsplit('/',1)[-1]); download(url,digest,size,temp/'package.zip',log); extract_safe(temp/'package.zip',temp/'expanded')
        if not locate_archive(key,temp/'expanded'): raise ValueError('El paquete no contiene el motor esperado')
        (temp/'expanded').rename(dest)
    core.save_config(dest/'origen.json',{'url':url,'sha256':digest,'bytes':size})
    return locate_archive(key,dest)


def install_module(key,log,run=subprocess.run):
    _,name,version=MODULES[key]; meta=read_json(f'https://pypi.org/pypi/{name}/{version}/json')
    hashes=sorted({x.get('digests',{}).get('sha256','') for x in meta.get('urls',[]) if x.get('packagetype')=='bdist_wheel' and not x.get('yanked')})
    if not hashes or not all(re.fullmatch('[a-f0-9]{64}',x) for x in hashes): raise ValueError('No hay hashes de wheels válidos')
    with tempfile.TemporaryDirectory() as tmp:
        req=Path(tmp)/'requirements.txt'; req.write_text(f'{name}=={version} '+ ' '.join('--hash=sha256:'+h for h in hashes)+'\n',encoding='ascii')
        args=[sys.executable,'-m','pip','--isolated','install','--index-url','https://pypi.org/simple','--only-binary=:all:','--no-deps','--require-hashes','-r',str(req)]
        if sys.prefix==sys.base_prefix: args.append('--user')
        result=run(args,check=False)
        if result.returncode: raise RuntimeError('pip no pudo instalar una wheel compatible.')
    # A newly created user site may not be visible until restart; check using fresh interpreter.
    r=run([sys.executable,'-c',f'import {MODULES[key][0]}'],check=False)
    if r.returncode: raise RuntimeError('El módulo instalado no se pudo importar.')
    return 'Módulo '+MODULES[key][0]


def ensure(key,config,base,log=lambda _:None):
    if key=='fqlite':
        java=ensure('java',config,base,log)
        if not java.get('ruta'): raise RuntimeError('FQLite necesita Java 21 o superior.')
        config['java']=java['ruta']
    if found:=locate(key,config,base): return {'estado':'ya_localizado','ruta':found}
    if key in core.PACKAGES:
        result=core.install_package(key); found=locate(key,config,base)
        return {'estado':'localizado' if found else 'no_localizado','ruta':found,'codigo':result['codigo']}
    found=install_archive(key,base,log) if key in ARCHIVES else install_module(key,log)
    return {'estado':'localizado' if found else 'no_localizado','ruta':found}
