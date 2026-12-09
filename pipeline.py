"""Coordinate existing read-only analysis steps on an authorized local copy."""
import json
from pathlib import Path
import engine as E
import advanced
import ewf


def run(source,output,log=print,cancel=None,tools=None,authorized=False,cap=64,hits=10000,sector=512):
    if not authorized: raise PermissionError('Se requiere autorización expresa.')
    source=Path(source).resolve(strict=True); E.separate(source,output)
    if not source.is_file() and not source.is_dir(): raise ValueError('Se requiere una copia local regular.')
    tools=dict(tools or {}); folder=source.is_dir(); allowed={'aleapp','exiftool'} if folder else {'tsk','photorec'}
    if not set(tools)<=allowed: raise ValueError('Motor no compatible con este origen.')
    E.check(cancel); case=E.new_case(output,'analisis_integrado',source); steps=[]
    def save(): E.jsonwrite(case/'flujo.json',{'pasos':steps,'nota':'Los motores externos son opcionales, se instalan aparte y se ejecutan solo sobre una copia de trabajo.'})
    def step(name,func,required=False):
        E.check(cancel); item={'nombre':name,'estado':'en_proceso'}; steps.append(item); save(); log('Etapa: '+name)
        try:
            result=func(); data=json.loads((result/'caso.json').read_text(encoding='utf-8'))
            item.update(estado=data['estado'],subcaso=str(result.relative_to(case))); save()
            if data['estado']=='cancelado': raise E.Cancelled()
            if data['estado']=='origen_modificado': raise RuntimeError('Origen modificado; se interrumpe el flujo.')
            if required and data['estado']!='completo': raise RuntimeError('No se completó la etapa requerida.')
            return result
        except E.Cancelled:
            item['estado']='cancelado'; save(); raise
        except Exception as exc:
            changed=item['estado']=='origen_modificado'; item.update(error=str(exc)); item['estado']='origen_modificado' if changed else 'error'; save(); log(f'{name}: {exc}')
            if required or changed: raise
            return None
    try:
        save(); working=source
        if folder:
            step('inventario y SQLite',lambda:E.inventory(source,case,True,log,cancel))
            step('catálogo y duplicados',lambda:advanced.catalog(source,case,log,cancel))
        else:
            if source.suffix.lower()=='.e01': working=step('exportación E01',lambda:ewf.export(source,case,log,cancel),True)/'imagen.raw'
            step('particiones y sistemas',lambda:advanced.inspect_image(working,case,log,cancel,sector))
            recovered=step('recuperación por firmas',lambda:E.carve_image(working,case,cap,hits,log,cancel))
            if recovered and (recovered/'recuperados').is_dir(): step('catálogo de candidatos',lambda:advanced.catalog(recovered/'recuperados',case,log,cancel))
        for tool,program in tools.items():
            step(tool,lambda:advanced.run_external(tool,program,working,case,log,cancel,0,sector))
        E.check(cancel); E.end_case(case,'completo' if all(s['estado']=='completo' for s in steps) else 'completo_con_errores',etapas=len(steps)); return case
    except E.Cancelled: E.end_case(case,'cancelado'); return case
    except Exception as exc: E.end_case(case,'error',error=str(exc)); log(str(exc)); return case
