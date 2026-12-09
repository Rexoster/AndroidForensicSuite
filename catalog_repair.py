"""Offline restoration of a corrupt catalog from a verified snapshot; preserve original."""
from pathlib import Path
import json, sqlite3, shutil, uuid, os
from contextlib import closing
import projects as P, engine as E

def validate(path,uid):
    path=P.no_links(path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
        c.execute('PRAGMA trusted_schema=OFF')
        if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('Integridad de catálogo incorrecta.')
        if c.execute('SELECT value FROM metadata WHERE key="uuid"').fetchone()!=(uid,):raise ValueError('Identidad de catálogo incorrecta.')
        for table in ('runs','items','events','exports'):
            c.execute('SELECT count(*) FROM '+table).fetchone()

def restore_snapshot(descriptor,cancel=None):
    descriptor=P.no_links(descriptor)
    if descriptor.suffix.lower()!=P.EXT or descriptor.stat().st_size>65536:raise ValueError('Descriptor inválido.')
    info=json.loads(descriptor.read_text(encoding='utf-8'))
    if info.get('format')!=P.FORMAT or info.get('schema')!=P.SCHEMA:raise ValueError('Formato incompatible.')
    work=P.no_links(descriptor.parent/'.afs_workspace');db=P.no_links(work/'catalogo.sqlite');snap=P.no_links(work/'respaldo_catalogo')
    if not work.is_dir() or not snap.is_dir():raise ValueError('No hay respaldos de catálogo.')
    # Reuse the project lock without opening the damaged database.
    holder=P.Project.__new__(P.Project);holder.work=work;holder.lock=None;P.no_links(work/'sesion.lock');holder.acquire_lock()
    try:
        for suffix in ('-wal','-shm','-journal'):
            if Path(str(db)+suffix).exists():raise ValueError('Hay archivos transaccionales pendientes. Conserva el conjunto y examínalo antes de restaurar.')
        if db.exists():
            try:validate(db,info['uuid'])
            except (ValueError,sqlite3.Error):pass
            else:raise ValueError('El catálogo actual está íntegro; no se reemplaza.')
        chosen=None
        for p in sorted(snap.glob('*.sqlite'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
            E.check(cancel)
            try:validate(p,info['uuid']);chosen=p;break
            except (ValueError,sqlite3.Error,OSError):continue
        if chosen is None:raise ValueError('No hay un respaldo válido de este proyecto.')
        audit=P.no_links(work/'reparaciones');audit.mkdir(exist_ok=True);run=audit/uuid.uuid4().hex;run.mkdir()
        tmp=work/('.catalogo_'+uuid.uuid4().hex+'.tmp');old=None
        try:
            if db.exists():
                old=run/'catalogo_original.sqlite';shutil.copyfile(db,old)
                if E.sha256(old,cancel)!=E.sha256(db,cancel):raise IOError('No se preservó el original.')
            shutil.copyfile(chosen,tmp);validate(tmp,info['uuid']);E.check(cancel)
            report={'snapshot':str(chosen),'snapshot_sha256':E.sha256(tmp,cancel),'original':str(old) if old else None,'original_sha256':E.sha256(old,cancel) if old else None,'fecha_utc':E.utc(),'aviso':'Los registros posteriores al respaldo pueden no figurar en el catálogo restaurado. No se eliminan las carpetas de evidencias.'}
            P.atomic_json(run/'reparacion.json',report)
            os.replace(tmp,db);return run/'reparacion.json'
        finally:tmp.unlink(missing_ok=True)
    finally:holder.close()

def rebuild_from_manifests(descriptor,cancel=None):
    """Re-index explicit manifests only. Never execute SQL from a damaged catalog.
    Results remain non-exportable until independently reviewed; historical actions are not invented.
    """
    import re, evidence, profiles
    descriptor=P.no_links(descriptor)
    if descriptor.suffix.lower()!=P.EXT or descriptor.stat().st_size>65536:raise ValueError('Descriptor inválido.')
    info=json.loads(descriptor.read_text(encoding='utf-8'))
    if info.get('format')!=P.FORMAT or info.get('schema')!=P.SCHEMA or not re.fullmatch('[0-9a-f]{32}',info.get('uuid','')):raise ValueError('Descriptor incompatible.')
    work=P.no_links(descriptor.parent/'.afs_workspace');db=P.no_links(work/'catalogo.sqlite');ops=P.no_links(work/'operaciones')
    if not ops.is_dir():raise ValueError('No existe el espacio de operaciones.')
    holder=P.Project.__new__(P.Project);holder.work=work;holder.lock=None;P.no_links(work/'sesion.lock');holder.acquire_lock()
    tmp=work/('.catalogo_'+uuid.uuid4().hex+'.tmp')
    try:
        for suffix in ('-wal','-shm','-journal'):
            if Path(str(db)+suffix).exists():raise ValueError('Hay archivos transaccionales pendientes; conserva el conjunto antes de reparar.')
        if db.exists():
            try:validate(db,info['uuid'])
            except (ValueError,sqlite3.Error):pass
            else:raise ValueError('El catálogo actual está íntegro; no se reemplaza.')
        audit=P.no_links(work/'reparaciones');audit.mkdir(exist_ok=True);run=audit/uuid.uuid4().hex;run.mkdir()
        report={'fecha_utc':E.utc(),'metodo':'reconstruccion_desde_manifiestos','operaciones':0,'candidatos_verificados':0,'omitidos':[],'aviso':'No se reconstruyen eventos, decisiones, exportaciones ni parámetros perdidos. Los candidatos quedan bloqueados para exportación; repite el análisis del origen para confirmar procedencia.'}
        # Create the same schema via the normal creation path, not from untrusted old SQL.
        import tempfile
        with tempfile.TemporaryDirectory(prefix='afs_rebuild_',dir=run) as scratch:
            new=P.Project.create(scratch,'catalogo');new.close();shutil.copyfile(new.db,tmp)
        with closing(sqlite3.connect(tmp)) as c:
            c.execute('UPDATE metadata SET value=? WHERE key="uuid"',(info['uuid'],))
            for group in sorted(ops.iterdir()):
                E.check(cancel)
                try:P.no_links(group)
                except ValueError:continue
                if not group.is_dir():continue
                for op in sorted(group.iterdir()):
                    E.check(cancel)
                    if not re.fullmatch('[0-9a-f]{32}',op.name):continue
                    try:P.no_links(op)
                    except ValueError:continue
                    if not op.is_dir():continue
                    cases=[]
                    for case in sorted(op.iterdir()):
                        try:P.no_links(case)
                        except ValueError:continue
                        if case.is_dir() and (case/'caso.json').is_file():cases.append(case)
                    if len(cases)!=1:
                        report['omitidos'].append({'operacion':op.name,'motivo':'Sin caso único identificable'});continue
                    case=cases[0]
                    try:
                        meta=json.loads(evidence.local_file(case,'caso.json').read_text(encoding='utf-8'))
                        if not isinstance(meta,dict):raise ValueError('Informe inválido')
                        rows=[]
                        if (case/'perfil.json').is_file():
                            rows=json.loads(evidence.local_file(case,'perfil.json').read_text(encoding='utf-8'))['archivos']
                        elif (case/'hallazgos.csv').is_file():
                            import csv
                            with evidence.local_file(case,'hallazgos.csv').open(encoding='utf-8-sig',newline='') as f:
                                rows=[{'archivo':r['archivo'],'categoria':r['tipo'],'ruta_origen':r['offset_hex'],'sha256':r['sha256'],'bytes':r['bytes']} for r in csv.DictReader(f)]
                        if not isinstance(rows,list):raise ValueError('Manifiesto inválido')
                    except (OSError,ValueError,KeyError,TypeError) as exc:
                        report['omitidos'].append({'operacion':op.name,'motivo':str(exc)});continue
                    c.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)',(op.name,'reindexado',None,str(meta.get('origen','')), '{}','reindexado',str(meta.get('inicio_utc',E.utc())),E.utc(),case.relative_to(work).as_posix(),None,'Reconstruido; historial original no disponible'))
                    report['operaciones']+=1
                    for row in rows:
                        E.check(cancel)
                        try:
                            p=evidence.local_file(case,row['archivo']);h=row['sha256'];n=int(row['bytes'])
                            if not re.fullmatch('[0-9a-f]{64}',h) or n!=p.stat().st_size or E.sha256(p,cancel)!=h:raise ValueError('Tamaño o hash diferente del manifiesto')
                            cat=P.TYPES.get(row.get('categoria'),row.get('categoria'));cat=cat if cat in P.CATS else 'otro'
                            cur=c.execute('INSERT OR IGNORE INTO items(run_id,path,name,category,origin,method,size,sha256,exportable) VALUES(?,?,?,?,?,?,?,?,0)',(op.name,p.relative_to(work).as_posix(),p.name,cat,str(row.get('ruta_origen','')),'reindexado_manifiesto',n,h))
                            report['candidatos_verificados']+=cur.rowcount
                        except (OSError,ValueError,TypeError,KeyError) as exc:report['omitidos'].append({'operacion':op.name,'archivo':str(row)[:200],'motivo':str(exc)})
            c.commit()
        if not report['operaciones']:raise ValueError('No hay informes de operaciones reconocibles; no se reemplaza el catálogo.')
        validate(tmp,info['uuid']);E.check(cancel)
        if db.exists():
            old=run/'catalogo_original.sqlite';shutil.copyfile(db,old)
            if E.sha256(old,cancel)!=E.sha256(db,cancel):raise IOError('No se preservó el catálogo original.')
            report['original_sha256']=E.sha256(old,cancel)
        report['nuevo_sha256']=E.sha256(tmp,cancel);P.atomic_json(run/'reconstruccion.json',report);E.check(cancel);os.replace(tmp,db)
        return run/'reconstruccion.json'
    finally:tmp.unlink(missing_ok=True);holder.close()
