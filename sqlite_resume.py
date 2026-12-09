"""Stage-level SQLite recovery checkpoints on local authorized copies.
No execution of recovered SQL. A running stage is repeated, completed stages are reused.
"""
import json, os, shutil, sqlite3, tempfile
from pathlib import Path
import engine as E, projects as P, sqlite_lab as L, dependencies as D

STAGES=('analisis','backup','recover','recover_sin_freelist')

def manifest(folder,cancel):
    result={}
    for p in sorted(folder.rglob('*')):
        P.no_links(p);E.check(cancel)
        if p.is_file() and p!=folder/'etapa.json':
            result[p.relative_to(folder).as_posix()]=E.sha256(p,cancel)
    return result

def run(source,output,config=None,log=print,cancel=None,*,authorized=False,progress=lambda n,t:None):
    if not authorized:raise PermissionError('Se requiere autorización expresa.')
    source=P.no_links(source).resolve(strict=True);E.separate(source,output)
    paths=L.input_paths(source)
    for p in paths:P.no_links(p);E.separate(p,output)
    case=P.no_links(Path(output)/'sqlite_checkpoint');case.mkdir(parents=True,exist_ok=True)
    state=P.no_links(case/'progreso.json');meta=P.no_links(case/'caso.json')
    if not meta.exists():E.jsonwrite(meta,{'version':E.VERSION,'modo':'sqlite_reanudable','origen':str(source),'inicio_utc':E.utc(),'estado':'en_proceso'})
    report={}; reused=[];status='error';err=None
    try:
        before={str(p):E.sha256(p,cancel) for p in paths};L.verify_inputs(source,before,cancel)
        if sum(p.stat().st_size for p in paths)>L.CAP:raise ValueError('Conjunto superior al límite de 512 MiB.')
        if state.exists():
            if json.loads(state.read_text(encoding='utf-8'))!=before:raise ValueError('El origen cambió desde el punto de control.')
        else:
            if any((case/k).exists() for k in STAGES):raise ValueError('Etapas sin punto de control.')
            E.jsonwrite(state,before)
        executable=D.locate('sqlitecli',config)
        for i,k in enumerate(STAGES):
            E.check(cancel);folder=P.no_links(case/k);record=P.no_links(folder/'etapa.json')
            if folder.exists():
                saved=json.loads(record.read_text(encoding='utf-8'))
                if saved['origen']!=before or saved['archivos']!=manifest(folder,cancel):raise ValueError('Etapa previa alterada: '+k)
                report[k]=saved['resultado'];reused.append(k);progress(i+1,len(STAGES));continue
            if k.startswith('recover') and (not executable or (k=='recover_sin_freelist' and report['recover']['estado']!='sql_candidato')):
                report[k]={'estado':'omitido','detalle':'Falta CLI compatible o recuperación inicial.'};continue
            # Build each stage in an isolated directory and publish only after checking source.
            with tempfile.TemporaryDirectory(prefix='.sqlite_stage_',dir=case) as tmp:
                root=Path(tmp);scratch=root/'scratch';scratch.mkdir();stage=root/'resultado';stage.mkdir()
                db,copy_hashes=L.copy_inputs(source,scratch,cancel)
                if copy_hashes!=before:raise IOError('Origen cambió entre etapas.')
                try:
                    if k=='analisis':result=E.analyze_sqlite(db,stage/'datos',cancel)
                    elif k=='backup':result=L.backup_validated(db,stage/'base_validada.db',cancel)
                    else:result=L.export_recover(db,stage,executable,cancel,ignore_freelist=k.endswith('sin_freelist'))
                except (OSError,ValueError,sqlite3.Error) as exc:result={'estado':'error','detalle':str(exc)}
                E.check(cancel);L.verify_inputs(source,before,cancel)
                report[k]=result
                # Failed/omitted stages are not committed; may retry after fixing dependency.
                if result.get('estado') in ('error','omitido'):continue
                if k=='backup' and result.get('estado')!='validado':continue
                if k=='analisis' and result.get('errores'):continue
                if k=='backup':
                    # This is the catalog's existing recognized format. Do not index until run is valid.
                    E.jsonwrite(stage/'laboratorio_sqlite.json',{'backup':result,'original_intacto':True})
                E.jsonwrite(stage/'etapa.json',{'origen':before,'resultado':result,'archivos':manifest(stage,cancel)})
                stage.rename(folder)
            progress(i+1,len(STAGES));log('Etapa SQLite guardada: '+k)
        E.check(cancel);L.verify_inputs(source,before,cancel)
        report.update(sha256_origen=before,original_intacto=True,etapas_reutilizadas=reused,nota='Registros candidatos; SQL no ejecutado. Reanudación por etapa, no por página.')
        E.jsonwrite(case/'laboratorio_sqlite.json',report)
        status='completo' if all((case/k/'etapa.json').is_file() for k in STAGES) else 'parcial'
        E.end_case(case,status,etapas_reutilizadas=reused,origen_sin_cambios=True)
        return case
    except E.Cancelled:status='cancelado'
    except Exception as exc:err=str(exc);log(err)
    E.end_case(case,status,error=err,etapas_reutilizadas=reused,origen_sin_cambios=False)
    return case
