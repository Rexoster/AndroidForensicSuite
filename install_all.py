"""Local dependency installation coordinator. No case data access."""
import dependencies as D
import dependency_health as H
import setup_core as C
from pathlib import Path
import tempfile


def execute(selected, config, base, log=print, progress=lambda n:None):
    """Install missing selected dependencies only; never equate a path with validation."""
    unknown=set(selected)-set(D.LABELS)
    if unknown: raise ValueError('Componentes desconocidos: '+', '.join(sorted(unknown)))
    config=dict(config)
    selected=set(selected)
    if 'fqlite' in selected: selected.add('java')
    order=['java']+[k for k in D.LABELS if k!='java']
    before=H.scan(config,base); attempts={}
    for k in order:
        if k not in selected: continue
        try:
            found=D.locate(k,config,base)
            if found:
                attempts[k]={'estado':'conservado','ruta':found}
            elif k=='fqlite' and not D.locate('java',config,base):
                attempts[k]={'estado':'bloqueado','error':'Java 21+ no disponible'}
            else:
                log('Instalando '+D.LABELS[k]); attempts[k]=D.ensure(k,config,base,log)
            path=attempts[k].get('ruta')
            if path and k not in D.MODULES: config[k]=path
        except Exception as exc: attempts[k]={'estado':'error','error':str(exc)}
        log(k+': '+attempts[k]['estado']); progress(len(attempts))
    C.refresh_path()
    after=H.scan(config,base)
    for k,info in after.items():
        if info.get('ruta') and k not in D.MODULES: config[k]=info['ruta']
    # Real functional recovery on synthetic data, not merely .help recover.
    cli=after.get('sqlitecli',{})
    functional={'estado':'omitido','detalle':'SQLite CLI no localizado o sin .recover.'}
    if cli.get('estado')=='verificado' and Path(cli.get('ruta','')).is_file():
        try:
            import fixture_checks
            log('SQLite: autoprueba de recuperación con 100 registros sintéticos.')
            with tempfile.TemporaryDirectory(prefix='afs_install_check_') as tmp:
                detail=fixture_checks.sqlite_recover_test(Path(tmp),cli['ruta'])
            functional={'estado':'correcto','detalle':detail}
        except Exception as exc:
            functional={'estado':'error','detalle':str(exc)}
            cli.update(estado='error',detalle='Falló la autoprueba .recover: '+str(exc))
    unresolved=[k for k,v in after.items() if v['estado']!='verificado']
    return config,{'antes':before,'intentos':attempts,'despues':after,'requieren_revision':unresolved,'autoprueba_sqlite_recover':functional,'estado':'verificado' if not unresolved else 'requiere_revision'}
