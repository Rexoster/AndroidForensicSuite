"""Passive inventory and file integrity review. Never launches or imports a dependency."""
import hashlib
import importlib.metadata
import json
import os
import re
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit
import setup_core as core

SOURCES = {
 'python': ('Python', 'https://www.python.org/downloads/windows/'),
 'adb': ('ADB / Google', 'https://developer.android.com/tools/releases/platform-tools'),
 'photorec': ('PhotoRec / CGSecurity', 'https://www.cgsecurity.org/wiki/TestDisk_Download'),
 'tsk': ('The Sleuth Kit', 'https://github.com/sleuthkit/sleuthkit/releases'),
 'aleapp': ('ALEAPP', 'https://github.com/abrignoni/ALEAPP/releases'),
 'fqlite': ('FQLite', 'https://github.com/pawlaszczyk/fqlite/releases'),
 'ffprobe': ('FFmpeg (compilaciones Windows enlazadas por el proyecto)', 'https://ffmpeg.org/download.html'),
 'exiftool': ('ExifTool', 'https://exiftool.org/'),
 'sqlitecli': ('SQLite CLI', 'https://www.sqlite.org/download.html'),
 'java': ('Java / Eclipse Adoptium', 'https://adoptium.net/'),
 'pyewf': ('libewf', 'https://github.com/libyal/libewf'),
 'pillow': ('Pillow', 'https://pypi.org/project/Pillow/'),
 'crypto': ('cryptography', 'https://pypi.org/project/cryptography/'),
}
MODULES = {'pyewf':'libewf-python','pillow':'Pillow','crypto':'cryptography'}
NETWORK_HOSTS = frozenset({'api.github.com','github.com','release-assets.githubusercontent.com','objects.githubusercontent.com','github-releases.githubusercontent.com','pypi.org','files.pythonhosted.org'})

def check_url(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in NETWORK_HOSTS or p.username or p.password or p.port not in (None,443):
        raise ValueError('URL de descarga no autorizada: '+str(url))
    return url

def plain_path(p):
    p=Path(p)
    return p.is_absolute() and not str(p).startswith(('\\\\','//')) and all(core.is_plain(q) for q in (p,*p.parents))

def locate_passive(key,config=None,base=None):
    # Use installed package metadata, not an import of its executable code.
    if key in MODULES:
        try:
            d=importlib.metadata.distribution(MODULES[key])
            return f'{d.metadata["Name"]} {d.version}'
        except (importlib.metadata.PackageNotFoundError, OSError, ValueError): return ''
    if key=='python':
        import sys
        return ('Runtime Python integrado: ' if getattr(sys,'frozen',False) else '') + str(Path(sys.executable).absolute())
    import dependencies as dep
    config=config or {}; base=Path(base or dep.base_dir())
    if key in config:
        p=Path(config[key]); value=dep.candidate(key,p) if plain_path(p) else ''
        if value: return value
    # Do not search the current directory, relative PATH entries or network paths.
    names=core.PACKAGES.get(key,('',()))[1] or {'tsk':('mmls.exe','mmls'),'aleapp':('aleapp.exe','aleapp.py'),'fqlite':()}[key]
    for entry in os.environ.get('PATH','').split(os.pathsep):
        p=Path(entry)
        if not p.is_absolute() or str(p).startswith(('\\\\','//')) or p==Path.cwd() or not plain_path(p):continue
        for name in names:
            f=p/name
            if f.is_file() and plain_path(f):
                value=dep.candidate(key,f)
                if value:return value
    if key in core.PACKAGES:
        f=core.locate(key,search_path=False)
        if f and plain_path(Path(f)):return f
        if key=='adb':
            for env in ('ANDROID_HOME','ANDROID_SDK_ROOT'):
                if os.environ.get(env):
                    p=Path(os.environ[env])/'platform-tools'/'adb.exe'
                    if p.is_file() and plain_path(p):return str(p)
        if key=='java':
            for env in ('ProgramFiles','ProgramFiles(x86)'):
                if os.environ.get(env):
                    for p in (Path(os.environ[env])/'Eclipse Adoptium').glob('*/bin/java.exe'):
                        if p.is_file() and plain_path(p):return str(p)
    elif key in dep.ARCHIVES:
        f=dep.locate_archive(key,base/'tools'/key)
        if f and plain_path(Path(f)):return f
    return ''

def inventory(config=None,base=None):
    results={}
    for k,(_,url) in SOURCES.items():
        p=locate_passive(k,config,base)
        results[k]={'ruta':p,'estado':'solo_localizado' if p else 'no_localizado','detalle':'Localización pasiva; autenticidad y funcionamiento no comprobados.' if p else 'No localizado en las rutas examinadas.','fuente':url}
    return results

def digest_file(path):
    p=Path(path).absolute()
    if not p.is_file() or not plain_path(p):raise ValueError('Se requiere un archivo regular local, sin enlaces.')
    h=hashlib.sha256()
    with p.open('rb') as f:
        before=os.fstat(f.fileno())
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
        after=os.fstat(f.fileno())
    now=p.stat()
    if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino) or (now.st_size,now.st_mtime_ns,now.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('El archivo cambió durante la lectura.')
    return h.hexdigest()

def review(key,path,version,expected):
    if key not in SOURCES:raise ValueError('Proveedor desconocido.')
    expected=expected.strip().lower()
    if not version.strip() or not re.fullmatch('[a-f0-9]{64}',expected):raise ValueError('Indica la versión y el SHA-256 publicado por el proveedor, obtenido independientemente.')
    actual=digest_file(path)
    return {'componente':key,'version_declarada':version.strip(),'fuente_referencia':SOURCES[key][1],'archivo':str(Path(path).absolute()),'sha256_esperado':expected,'sha256_real':actual,'estado':'coincide' if actual==expected else 'rechazado','firma_digital':'no_comprobada','antivirus':'no_comprobado','fecha_utc':datetime.now(timezone.utc).isoformat()}
