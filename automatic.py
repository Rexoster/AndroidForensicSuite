"""Consent-based ADB discovery and logical acquisition orchestration, no privilege changes."""
from pathlib import Path
import csv, json, os, shutil, subprocess, sys, time
import engine as E
import advanced


def resolve_adb(value='adb'):
    value=value.strip() or 'adb'
    if value not in ('adb','adb.exe'):
        p=Path(value).expanduser()
        if p.is_file(): return str(p.resolve())
        raise FileNotFoundError('No se encuentra ADB en la ruta indicada.')
    exe='adb.exe' if sys.platform=='win32' else 'adb'
    here=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
    candidates=[here/'platform-tools'/exe,here/exe]
    for var in ('ANDROID_HOME','ANDROID_SDK_ROOT'):
        if os.environ.get(var): candidates.append(Path(os.environ[var])/'platform-tools'/exe)
    if os.environ.get('LOCALAPPDATA'): candidates.append(Path(os.environ['LOCALAPPDATA'])/'Android'/'Sdk'/'platform-tools'/exe)
    for p in candidates:
        if p.is_file(): return str(p.resolve())
    found=shutil.which(value) or shutil.which(exe)
    if found: return str(Path(found).resolve())
    raise FileNotFoundError('ADB no encontrado. Instala Platform-Tools oficiales o selecciona adb.exe.')


def options():
    return {'creationflags':subprocess.CREATE_NO_WINDOW} if sys.platform=='win32' else {}


def parse_devices(text):
    result=[]; seen=set(); header=False
    for line in text.splitlines():
        if line.strip()=='List of devices attached': header=True; continue
        if not header: continue
        parts=line.split()
        if len(parts)<2 or parts[0].startswith(('*','-')) or parts[0] in seen: continue
        serial,state=parts[:2]; attrs={}
        for token in parts[2:]:
            if ':' in token:
                k,v=token.split(':',1); attrs[k]=v
        seen.add(serial)
        result.append({'serial':serial,'state':state,'model':attrs.get('model','').replace('_',' '),'product':attrs.get('product',''),'transport_id':attrs.get('transport_id',''),'usb':attrs.get('usb','')})
    return result


def discover(adb='adb'):
    exe=resolve_adb(adb)
    r=subprocess.run([exe,'devices','-l'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=8,check=True,**options())
    return parse_devices(r.stdout)


def select_ready(devices,serial):
    if not serial or serial.startswith('-') or any(c.isspace() for c in serial): raise ValueError('Serie ADB inválida.')
    found=[d for d in devices if d['serial']==serial]
    if len(found)!=1 or found[0]['state']!='device': raise ValueError('El dispositivo seleccionado no está disponible o autorizado. Revisa el USB y acepta la autorización en el teléfono.')
    return found[0]


def label(d):
    status={'device':'Listo','unauthorized':'Autorizar en Android','offline':'Sin conexión'}.get(d['state'],d['state'])
    return f"{d['model'] or 'Android'} | {d['serial']} | {status}"


def run_pull(exe,device,folder,logfile,cancel):
    transport=device.get('transport_id','')
    selector=['-t',transport] if transport.isdecimal() else ['-s',device['serial']]
    # Explicitly target the selected transport, not the first connected device.
    cmd=[exe,*selector,'pull','-a','/sdcard/.',str(folder)]
    with logfile.open('wb') as f:
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,**options())
        try:
            while p.poll() is None:
                E.check(cancel); time.sleep(.2)
        finally:
            if p.poll() is None:
                p.terminate()
                try: p.wait(timeout=5)
                except subprocess.TimeoutExpired: p.kill(); p.wait()
    E.check(cancel)
    return p.returncode


def automatic_case(adb,serial,output,log=print,cancel=None,authorized=False,expected_transport=None):
    if not authorized: raise PermissionError('Confirma la autorización del dispositivo y sus datos.')
    E.check(cancel); exe=resolve_adb(adb); device=select_ready(discover(exe),serial)
    if expected_transport and device['transport_id']!=expected_transport: raise ValueError('La conexión cambió. Selecciona nuevamente el dispositivo.')
    E.check(cancel)
    case=E.new_case(output,'ADB_automatico_logico',serial); folder=case/'copia'; folder.mkdir()
    steps={}; report={'dispositivo':device,'alcance':'Almacenamiento compartido accesible; no es imagen física ni extracción de datos privados protegidos.','hashes':'SHA-256 de la copia local, no verificación contra el teléfono.','pasos':steps}
    def save(): E.jsonwrite(case/'asistente.json',report)
    def step(name,state,**kw): steps[name]={'estado':state,**kw}; save()
    def child(name,func):
        E.check(cancel); step(name,'en_proceso'); path=func(); state=json.loads((path/'caso.json').read_text(encoding='utf-8')); step(name,state['estado'],subcaso=str(path.relative_to(case))); E.check(cancel); return state
    try:
        save(); log(f'Caso: {case}'); log('[1/4] Copia lógica autorizada (puede ser parcial).'); step('adquisicion','en_proceso')
        rc=run_pull(exe,device,folder,case/'adb.log',cancel)
        step('adquisicion','completo' if rc==0 else 'parcial',codigo_adb=rc)
        if rc: log('ADB informó un error; se analizará únicamente la copia parcial disponible.')
        log('[2/4] Inventario SHA-256 y bases SQLite accesibles.')
        inv=child('inventario',lambda:E.inventory(folder,case,True,log,cancel))
        log('[3/4] Clasificación, cronología de archivos y duplicados.')
        cat=child('catalogo',lambda:advanced.catalog(folder,case,log,cancel))
        log('[4/4] Resumen del caso.')
        final='completo' if rc==0 and inv['estado']==cat['estado']=='completo' else 'completo_con_errores'
        E.end_case(case,final,adquisicion_parcial=rc!=0,archivos=inv.get('archivos',0),bases_sqlite=inv.get('bases_sqlite',0),alcance='logico_compartido'); return case
    except E.Cancelled:
        for v in steps.values():
            if v['estado']=='en_proceso': v['estado']='cancelado'
        save(); E.end_case(case,'cancelado'); log(f'Copia y resultados parciales: {case}'); return case
    except Exception as e:
        for v in steps.values():
            if v['estado']=='en_proceso': v['estado']='error'
        save(); E.end_case(case,'error',error=str(e)); raise RuntimeError(f'{e}. Caso conservado en {case}') from e
