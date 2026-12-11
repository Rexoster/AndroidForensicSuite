"""Conservative ownership ledger. Never infer ownership from a detected path."""
import hashlib, json, os, re, stat, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone
import setup_core as C
import dependencies as D
import trust_review as T


def ledger(base):
    p=Path(base)/'dependencias_propias.json'
    if not p.exists(): return {}
    if not T.plain_path(p): raise ValueError('Registro de propiedad no regular.')
    data=json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(data,dict): raise ValueError('Registro de propiedad inválido.')
    return data


def save(base,key,record):
    data=ledger(base); data[key]=dict(record,fecha_utc=datetime.now(timezone.utc).isoformat())
    C.save_config(Path(base)/'dependencias_propias.json',data)


def winget_state(key,run=None):
    from supervised_install import winget_command
    exe=winget_command(key)[0]; pkg=C.PACKAGES[key][0]
    result=(run or subprocess.run)([exe,'list','--id',pkg,'--exact','--source','winget','--disable-interactivity'],cwd=str(Path(os.environ['SystemRoot'])/'System32'),capture_output=True,check=False,shell=False,timeout=60)
    if result.returncode & 0xffffffff == 0x8a150014: return None
    if result.returncode!=0: raise RuntimeError('No se pudo comprobar el catálogo instalado de WinGet.')
    # Store only exact package row, not localized headings or progress animation.
    raw=result.stdout.decode('utf-8',errors='replace') if isinstance(result.stdout,bytes) else result.stdout
    matches=[line.strip() for line in raw.splitlines() if pkg in line.split()]
    if len(matches)!=1: raise RuntimeError('Identidad WinGet ambigua.')
    return ' '.join(matches[0].split())


def archive_root(base,key,path):
    parent=Path(base).absolute()/'tools'/key; p=Path(path).absolute()
    rel=p.relative_to(parent)
    if not rel.parts or not re.fullmatch('[a-f0-9]{20}',rel.parts[0]): raise ValueError('Ruta no administrada.')
    root=parent/rel.parts[0]
    if not T.plain_path(root) or not root.is_dir(): raise ValueError('Ruta no regular.')
    return root


def snapshot(root):
    result={}
    for folder,dirs,files in os.walk(root,followlinks=False):
        for name in dirs+files:
            p=Path(folder)/name
            if not C.is_plain(p): raise ValueError('Enlace o punto de reanálisis detectado.')
            if name in dirs:
                if not p.is_dir(): raise ValueError('Directorio no regular.')
                continue
            if not stat.S_ISREG(p.stat().st_mode) or p.stat().st_nlink!=1: raise ValueError('Archivo no regular o compartido.')
            with p.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
            result[p.relative_to(root).as_posix()]=digest
    return result


def record_archive(base,key,path,existing):
    root=archive_root(base,key,path)
    if root.name in existing: return
    save(base,key,{'tipo':'archivo','ruta':str(root),'archivos':snapshot(root),'estado':'instalado'})


def eligible(base,key):
    r=ledger(base).get(key,{})
    return r.get('estado')=='instalado' and ((key in C.PACKAGES and r.get('tipo')=='winget') or (key in D.ARCHIVES and r.get('tipo')=='archivo'))


def remove(base,key,*,approved=False,run=None):
    if not approved or not eligible(base,key): raise ValueError('Sin autorización o propiedad comprobada.')
    r=ledger(base)[key]
    if key=='java' and T.locate_passive('fqlite',D.effective_config(base),base): raise ValueError('Retira FQLite antes de Java.')
    if r['tipo']=='winget':
        from supervised_install import winget_command
        if winget_state(key,run)!=r['identidad']: raise ValueError('El paquete cambió o no se encuentra; usa Aplicaciones instaladas de Windows.')
        exe=winget_command(key)[0]; pkg=C.PACKAGES[key][0]
        result=(run or subprocess.run)([exe,'uninstall','--id',pkg,'--exact','--source','winget','--interactive'],cwd=str(Path(os.environ['SystemRoot'])/'System32'),check=False,shell=False)
        if result.returncode or winget_state(key,run) is not None: raise RuntimeError('Desinstalación no confirmada por WinGet.')
    else:
        root=archive_root(base,key,r['ruta'])
        if snapshot(root)!=r['archivos']: raise ValueError('Contenido modificado o añadido; no se eliminará ningún archivo.')
        # No recursive deletion. Remove only recorded files; empty directories only.
        for name in r['archivos']:
            p=root/name
            if not T.plain_path(p): raise ValueError('Archivo cambió durante la operación.')
            p.unlink()
        for folder,dirs,files in os.walk(root,topdown=False,followlinks=False):
            Path(folder).rmdir()
    save(base,key,dict(r,estado='desinstalado'))
    C.refresh_path()
    return 'Desinstalación confirmada: '+key
