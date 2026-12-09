"""Recovery of explicitly selected, local, authorized SQLite copies.
Never opens originals with SQLite; never executes generated recovery SQL.
"""
import sqlite3, subprocess, time, tempfile
from pathlib import Path
import engine as E
import setup_core as C
import dependencies as D

CAP=512*1024**2


def input_paths(source):
    source=Path(source).absolute()
    if not source.is_file() or not C.is_plain(source): raise ValueError('Selecciona un archivo SQLite regular.')
    paths=[source]
    for suffix in ('-wal','-journal'):
        p=Path(str(source)+suffix)
        if p.exists() or p.is_symlink():
            if not p.is_file() or not C.is_plain(p): raise ValueError('Sidecar no regular.')
            paths.append(p)
    return paths


def verify_inputs(source, before, cancel=None):
    paths=input_paths(source)
    if {str(p) for p in paths}!=set(before) or any(E.sha256(p,cancel)!=before[str(p)] for p in paths):
        raise IOError('El conjunto de origen cambió durante el análisis.')


def copy_inputs(source, dest, cancel=None, max_bytes=CAP):
    source=Path(source).absolute(); dest=Path(dest).absolute()
    paths=input_paths(source)
    if sum(p.stat().st_size for p in paths)>max_bytes: raise ValueError('El conjunto supera el límite de 512 MiB.')
    before={str(p):E.sha256(p,cancel) for p in paths}
    for p in paths:
        target=dest/('copia.db'+p.name[len(source.name):])
        with p.open('rb') as f,target.open('xb') as g:
            while block:=f.read(E.MIB): E.check(cancel); g.write(block)
        if E.sha256(target,cancel)!=before[str(p)]: raise IOError('Copia inconsistente.')
    verify_inputs(source,before,cancel)
    return dest/'copia.db',before


def backup_validated(db, target, cancel=None):
    # The input is a private disposable copy, including its sidecars. SQLite may replay them there.
    from contextlib import closing
    with closing(sqlite3.connect(db)) as src:
        src.execute('PRAGMA trusted_schema=OFF'); src.execute('PRAGMA query_only=ON')
        src.set_progress_handler(lambda: int(bool(cancel and cancel.is_set())),10000)
        result=src.execute('PRAGMA integrity_check(1)').fetchone()[0]
        if result!='ok': return {'estado':'corrupta','detalle':str(result)}
        if target.exists(): raise FileExistsError(target)
        dst=sqlite3.connect(target)
        try:
            src.backup(dst,pages=128,progress=lambda *_:E.check(cancel))
            dst.execute('PRAGMA trusted_schema=OFF')
            if dst.execute('PRAGMA integrity_check(1)').fetchone()[0]!='ok': raise ValueError('Derivado inválido.')
        finally: dst.close()
    return {'estado':'validado','archivo':target.name,'sha256':E.sha256(target,cancel)}


def export_recover(db, dest, executable, cancel=None, timeout=300, max_bytes=CAP, *, ignore_freelist=False):
    """Official SQLite recovery CLI, SQL output only. No SQL replay or shell."""
    if not executable: return {'estado':'omitido','detalle':'Falta SQLite CLI con .recover.'}
    dest=Path(dest).absolute(); db=Path(db).absolute(); name='recuperacion_sin_freelist.sql' if ignore_freelist else 'recuperacion.sql'; part=dest/(name+'.part'); final=dest/name
    E.check(cancel)
    exe=Path(executable)
    if exe.parent!=Path('.') or exe.is_file(): executable=str(exe.absolute())
    if final.exists() or part.exists(): raise FileExistsError('Salida existente.')
    started=time.monotonic()
    try:
        with part.open('xb') as out,tempfile.TemporaryFile() as err:
            # -init with an empty file avoids loading user's .sqliterc.
            with tempfile.NamedTemporaryFile(dir=dest,delete=False) as init: initpath=Path(init.name)
            try:
                proc=subprocess.Popen([str(executable),'-batch','-bail','-init',str(initpath),'-readonly',str(db),'.recover --ignore-freelist' if ignore_freelist else '.recover'],stdin=subprocess.DEVNULL,stdout=out,stderr=err,shell=False,cwd=dest)
                try:
                    while proc.poll() is None:
                        E.check(cancel)
                        if time.monotonic()-started>timeout or part.stat().st_size>max_bytes: raise ValueError('Límite de tiempo o salida de recuperación.')
                        time.sleep(.05)
                finally:
                    if proc.poll() is None: proc.kill(); proc.wait()
                out.flush(); err.seek(0); detail=err.read(4096).decode('utf-8','replace')
                if proc.returncode or not 0<part.stat().st_size<=max_bytes: return {'estado':'error','detalle':detail or f'Código {proc.returncode} / salida vacía'}
            finally: initpath.unlink(missing_ok=True)
        E.check(cancel); part.rename(final)
        return {'estado':'sql_candidato','ignora_freelist':ignore_freelist,'archivo':final.name,'sha256':E.sha256(final,cancel),'detalle':detail,'nota':'SQL de recuperación no ejecutado ni validado como base; puede contener filas huérfanas o actuales.'}
    finally: part.unlink(missing_ok=True)


def run(source, output, config=None, log=print, cancel=None):
    source=Path(source).absolute(); E.separate(source,output)
    if not source.is_file() or not C.is_plain(source): raise ValueError('Archivo de origen no regular.')
    case=E.new_case(output,'sqlite_laboratorio',source)
    try:
        with tempfile.TemporaryDirectory(prefix='sqlite_',dir=case) as tmp:
            db,before=copy_inputs(source,Path(tmp),cancel)
            report={'sha256_origen':before,'notas':['Los registros residuales son candidatos; no prueban eliminación. SQL de .recover no se ejecuta.']}
            log('Analizando copia y sidecars…')
            try: report['analisis']=E.analyze_sqlite(db,case/'analisis',cancel)
            except (OSError,ValueError,sqlite3.Error) as exc: report['analisis']={'estado':'error','detalle':str(exc)}
            try: report['backup']=backup_validated(db,case/'base_validada.db',cancel)
            except (OSError,ValueError,sqlite3.Error) as exc:
                (case/'base_validada.db').unlink(missing_ok=True); report['backup']={'estado':'error','detalle':str(exc)}
            # Fresh copy: backup may have checkpointed the previous working copy.
            fresh=Path(tmp)/'recover'; fresh.mkdir(); db2,second=copy_inputs(source,fresh,cancel)
            if second!=before: raise IOError('El conjunto de origen cambió entre etapas.')
            executable=D.locate('sqlitecli',config)
            try: report['recover']=export_recover(db2,case,executable,cancel)
            except (OSError,ValueError) as exc: report['recover']={'estado':'error','detalle':str(exc)}
            # Independent second run: comparison without free pages. Never replay user SQL.
            if report['recover']['estado']=='sql_candidato':
                alt=Path(tmp)/'recover_sin_freelist'; alt.mkdir()
                db3,third=copy_inputs(source,alt,cancel)
                if third!=before: raise IOError('El conjunto de origen cambió entre etapas.')
                try:
                    report['recover_sin_freelist']=export_recover(db3,case,executable,cancel,ignore_freelist=True)
                except (OSError,ValueError) as exc: report['recover_sin_freelist']={'estado':'error','detalle':str(exc)}
                report['comparacion_recover']={'salidas_identicas': report['recover']['sha256']==report['recover_sin_freelist'].get('sha256') if report['recover_sin_freelist']['estado']=='sql_candidato' else None,'nota':'Diferencias de SQL no prueban que una fila se haya eliminado.'}
            E.check(cancel)
            verify_inputs(source,before,cancel)
            report['original_intacto']=True
        E.jsonwrite(case/'laboratorio_sqlite.json',report)
        E.end_case(case,'completo' if report['backup']['estado']=='validado' and report['recover']['estado']=='sql_candidato' and report.get('recover_sin_freelist',{}).get('estado')=='sql_candidato' and not report['analisis'].get('errores') and report['analisis'].get('estado')!='error' else 'parcial',reporte='laboratorio_sqlite.json')
    except E.Cancelled: E.end_case(case,'cancelado')
    except Exception as exc: E.end_case(case,'error',error=str(exc)); raise
    return case
