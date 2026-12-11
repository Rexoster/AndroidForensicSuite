"""Explicit, interactive dependency installation. No antivirus overrides or automatic probes."""
import os, sys, subprocess, re, tempfile, json
from pathlib import Path
from datetime import datetime, timezone
import setup_core as C
import dependencies as D
import trust_review as T
import dependency_remove as R

ORDER=('java','sqlitecli','adb','photorec','ffprobe','exiftool','tsk','aleapp','fqlite','pyewf','pillow','crypto')
PYPI={'pyewf':(('libewf-python','20260924'),),'pillow':(('Pillow','13.0.0'),),'crypto':(('cryptography','46.0.7'),('cffi','2.0.0'),('pycparser','2.23'))}

def winget_command(key):
    if sys.platform!='win32': raise RuntimeError('WinGet requiere Windows.')
    local=os.environ.get('LOCALAPPDATA')
    if not local: raise RuntimeError('LOCALAPPDATA no disponible.')
    path=Path(local)/'Microsoft'/'WindowsApps'/'winget.exe'
    if not path.is_absolute() or not path.is_file(): raise RuntimeError('No se encuentra WinGet de App Installer. Consulta Microsoft Store.')
    return [str(path),*C.command(key)[1:]]

def install_winget(key,log,run=None):
    args=[*winget_command(key),'--no-upgrade']
    log('WinGet interactivo: '+C.PACKAGES[key][0]+' (versión resuelta por el catálogo).')
    system=Path(os.environ['SystemRoot'])/'System32'
    result=(run or subprocess.run)(args,cwd=str(system),check=False,shell=False)
    if result.returncode: raise RuntimeError(f'WinGet terminó con código {result.returncode}. Revisa la consola y Norton; no se reintentará automáticamente.')
    C.refresh_path()

def select_wheel(name,version,metadata,tags,parse):
    info=metadata.get('info',{})
    norm=lambda x: re.sub(r'[-_.]+','-',x).lower()
    if norm(info.get('name',''))!=norm(name) or info.get('version')!=version:raise ValueError('Identidad PyPI no coincide.')
    rank={tag:i for i,tag in enumerate(tags)}; options=[]
    for item in metadata.get('urls',[]):
        filename=item.get('filename',''); digest=item.get('digests',{}).get('sha256',''); url=item.get('url',''); size=item.get('size',0)
        if item.get('packagetype')!='bdist_wheel' or item.get('yanked') or not re.fullmatch(r'[A-Za-z0-9_.-]+\.whl',filename):continue
        if not re.fullmatch(r'[a-f0-9]{64}',digest) or not isinstance(size,int) or not 0<size<=D.LIMIT:continue
        if not url.startswith('https://files.pythonhosted.org/') or url.rsplit('/',1)[-1]!=filename:continue
        T.check_url(url)
        try: n,v,_,wheel_tags=parse(filename)
        except ValueError:continue
        if norm(str(n))!=norm(name) or str(v)!=version:continue
        matches=[rank[t] for t in wheel_tags if t in rank]
        if matches:options.append((min(matches),filename,url,digest,size))
    if not options:raise ValueError('No hay wheel compatible y verificada para '+name+' '+version)
    return min(options)

def install_wheels(key,log,run=None):
    if getattr(sys,'frozen',False):
        raise RuntimeError('Los módulos Python se incorporan durante la compilación del EXE. Si falta uno, solicita una compilación corregida y firmada; no se modifica el runtime instalado.')
    # pip is part of the already authorized Python environment. Never build source packages.
    from pip._vendor.packaging.tags import sys_tags
    from pip._vendor.packaging.utils import parse_wheel_filename
    run=run or subprocess.run; receipts=[]; tags=list(sys_tags())
    with tempfile.TemporaryDirectory(prefix='afs-wheels-') as tmp:
        root=Path(tmp); lines=[]
        for name,version in PYPI[key]:
            _,filename,url,digest,size=select_wheel(name,version,D.read_json(f'https://pypi.org/pypi/{name}/{version}/json'),tags,parse_wheel_filename)
            log('PyPI: '+filename); D.download(url,digest,size,root/filename,log)
            receipts.append({'nombre':name,'version':version,'url':url,'sha256':digest,'bytes':size})
            lines.append(f'{name}=={version} --hash=sha256:{digest}')
        req=root/'requirements.txt';req.write_text('\n'.join(lines)+'\n',encoding='ascii')
        args=[sys.executable,'-E','-m','pip','--isolated','install','--no-index','--find-links',str(root),'--only-binary=:all:','--require-hashes','-r',str(req)]
        if sys.prefix==sys.base_prefix:args.append('--user')
        result=run(args,cwd=str(root),check=False,shell=False)
        if result.returncode:raise RuntimeError('pip no pudo instalar las wheels verificadas. Consulta la consola; no se instalarán alternativas.')
    return receipts

def execute(selected,config,base,log=print,progress=lambda n:None,*,approved=False):
    if not approved:raise ValueError('Se requiere autorización explícita tras revisar AFS y sus fuentes.')
    selected=set(selected)
    if selected-set(ORDER):raise ValueError('Componente no permitido.')
    if 'fqlite' in selected:selected.add('java')
    base=Path(base); config=dict(config); attempts={}; halted=False
    before=T.inventory(config,base)
    for key in ORDER:
        if key not in selected:continue
        if halted:attempts[key]={'estado':'pendiente_tras_error'};continue
        if before[key]['ruta']:
            attempts[key]={'estado':'conservado_sin_validar','ruta':before[key]['ruta']}
        else:
            try:
                log('Instalando: '+T.SOURCES[key][0]); receipt=[]
                if key in C.PACKAGES:
                    prior='desconocido'
                    try: prior=R.winget_state(key)
                    except Exception as exc: log('Propiedad no comprobable: '+str(exc))
                    install_winget(key,log)
                    if prior is None:
                        try:
                            identity=R.winget_state(key)
                            if identity: R.save(base,key,{'tipo':'winget','identidad':identity,'estado':'instalado'})
                        except Exception as exc: log('No se registró propiedad: '+str(exc))
                elif key in D.ARCHIVES:
                    existing={p.name for p in (base/'tools'/key).glob('*')}
                    path=D.install_archive(key,base,log)
                    if not path:raise RuntimeError('Archivo instalado no localizado.')
                    config[key]=path
                    try: R.record_archive(base,key,path,existing)
                    except Exception as exc: log('No se registró propiedad: '+str(exc))
                else:receipt=install_wheels(key,log)
                path=T.locate_passive(key,config,base)
                # Metadata for a freshly created user-site may require restart.
                if not path and key not in PYPI:raise RuntimeError('Instalación terminó, pero no se localizó el componente.')
                if path and key not in PYPI:config[key]=path
                attempts[key]={'estado':'instalado_pendiente_revision','ruta':path,'archivos':receipt}
            except Exception as exc:
                attempts[key]={'estado':'error','error':str(exc)}; halted=True
        log(key+': '+attempts[key]['estado']);progress(len(attempts))
        D.persist_config(config,base)
    after=T.inventory(config,base)
    report={'fecha_utc':datetime.now(timezone.utc).isoformat(),'antes':before,'intentos':attempts,'despues':after,'estado':'interrumpido_por_error' if halted else 'terminado_pendiente_revision','antivirus':'no_comprobado','firmas':'no_comprobadas'}
    C.save_config(base/'ultima_instalacion.json',report)
    return config,report
