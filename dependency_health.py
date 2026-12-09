"""Functional local checks; no device data is read, no package is installed."""
import subprocess, os
from pathlib import Path
import dependencies as D
import multimedia as M


def version_check(executable, args, run=subprocess.run):
    try:
        p=run([str(executable),*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',timeout=8,check=False,shell=False)
        info=(p.stdout+'\n'+p.stderr).strip()[:800]
        if p.returncode or not info: return {'estado':'error','detalle':info or f'Código {p.returncode}'}
        return {'estado':'verificado','detalle':info.splitlines()[0]}
    except (OSError,subprocess.SubprocessError) as exc:
        return {'estado':'error','detalle':str(exc)}


def inspect(key,path,config=None,run=subprocess.run):
    if not path: return {'estado':'no_localizado','ruta':'','detalle':'No se encontró una instalación compatible.'}
    result={'ruta':path}; config=dict(config or {})
    if key=='ffprobe':
        checks={}
        for name in ('ffprobe','ffmpeg','ffplay'):
            try: exe=M.executable({**config,'ffprobe':path},name); checks[name]=version_check(exe,['-version'],run)
            except (ValueError,OSError) as exc: checks[name]={'estado':'error','detalle':str(exc)}
        result.update(estado='verificado' if all(c['estado']=='verificado' for c in checks.values()) else 'incompleto',detalle='; '.join(f'{n}: {c["estado"]}' for n,c in checks.items()),pruebas=checks)
    elif key=='tsk':
        checks={}
        for name in ('mmls','fsstat','fls'):
            p=Path(path)/name
            if not p.is_file(): p=p.with_suffix('.exe')
            checks[name]=version_check(p,['-V'],run)
        result.update(estado='verificado' if all(c['estado']=='verificado' for c in checks.values()) else 'incompleto',detalle='; '.join(f'{n}: {c["estado"]}' for n,c in checks.items()),pruebas=checks)
    elif key=='sqlitecli':
        result.update(version_check(path,['-version'],run))
        if result['estado']=='verificado':
            # Check presence of the recovery command, not just the executable.
            check=version_check(path,['-batch','-init',os.devnull,':memory:','.help recover'],run)
            if check['estado']!='verificado' or '.recover' not in check['detalle']:
                result.update(estado='incompleto',detalle='No se comprobó el comando .recover.')
            else: result['detalle']+=' / .recover disponible (sin prueba funcional)'
    elif key in ('adb','exiftool','java'):
        result.update(version_check(path,{'adb':['version'],'exiftool':['-ver'],'java':['-version']}[key],run))
    elif key=='pillow':
        try:
            from PIL import Image
            import io
            f=io.BytesIO(); Image.new('RGB',(2,2),'red').save(f,format='PNG'); f.seek(0)
            with Image.open(f) as im: im.load(); assert im.size==(2,2)
            result.update(estado='verificado',detalle='Codificación y decodificación PNG local correctas.')
        except Exception as exc: result.update(estado='error',detalle=str(exc))
    elif key=='pyewf':
        try:
            import pyewf
            h=pyewf.handle(); del h
            result.update(estado='api_verificada',detalle='Handle creado; falta probar una imagen E01 real.')
        except Exception as exc: result.update(estado='error',detalle=str(exc))
    else:
        result.update(estado='solo_localizado',detalle='No se ejecuta automáticamente: requiere prueba de integración específica.')
    return result


def scan(config=None,base=None,run=subprocess.run):
    paths=D.scan(config,base)
    return {key:inspect(key,path,config,run) for key,path in paths.items()}


def summarize(results):
    """Count actual version/functional checks separately from merely located tools."""
    counts={'verificados':0,'no_localizados':0,'requieren_revision':0}
    for result in results.values():
        state=result.get('estado')
        if state=='verificado': counts['verificados']+=1
        elif state=='no_localizado': counts['no_localizados']+=1
        else: counts['requieren_revision']+=1
    return counts
