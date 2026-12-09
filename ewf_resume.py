"""Resumable RAW derivative of an authorized local E01 series.
The prefix is compared byte for byte with the backend on every restart. No source writes.
"""
import hashlib, json, os, shutil
from pathlib import Path
import engine as E, ewf, projects as P

CHUNK=4*E.MIB

def run(source, output, log=print, cancel=None, *, authorized=False, backend=None, max_bytes=512*1024**3, progress=lambda n,t:None):
    if not authorized: raise PermissionError('Se requiere autorización expresa.')
    source=P.no_links(source).resolve(strict=True)
    if source.suffix.lower()!='.e01' or not source.is_file(): raise ValueError('Selecciona el primer segmento E01.')
    if backend is None:
        try: import pyewf as backend
        except ImportError as exc: raise RuntimeError('Falta pyewf; instala la dependencia oficial.') from exc
    paths=tuple(P.no_links(p).resolve(strict=True) for p in backend.glob(str(source)))
    if not paths or paths[0]!=source or any(p.parent!=source.parent or not p.is_file() for p in paths): raise ValueError('Serie EWF inválida.')
    ewf.validate_segments(paths,source)
    if ewf.series_on_disk(source)!=set(paths): raise ValueError('Serie EWF incompleta o discrepante.')
    for p in paths: E.separate(p,output)
    case=P.no_links(Path(output)/'ewf_checkpoint');case.mkdir(parents=True,exist_ok=True)
    state=P.no_links(case/'progreso.json');tmp=P.no_links(case/'imagen.raw.part');dest=P.no_links(case/'imagen.raw');meta=P.no_links(case/'caso.json')
    if not meta.exists(): E.jsonwrite(meta,{'version':E.VERSION,'modo':'ewf_reanudable','origen':str(source),'inicio_utc':E.utc(),'estado':'en_proceso'})
    pos=0; prefix=0; h=None; status='error'; error=None; initial=None
    try:
        initial={str(p):E.sha256(p,cancel) for p in paths}
        settings={'segmentos':initial,'max_bytes':max_bytes}
        if state.exists():
            if json.loads(state.read_text(encoding='utf-8'))!=settings: raise ValueError('Origen o límites cambiaron desde el punto de control.')
        else:
            if tmp.exists() or dest.exists(): raise ValueError('Existe una copia sin punto de control; no se reutiliza.')
            E.jsonwrite(state,settings)
        handle=backend.handle();handle.open([str(p) for p in paths])
        try:
            size=int(handle.get_media_size())
            if not 0<size<=max_bytes: raise ValueError('Tamaño lógico fuera de límites.')
            if tmp.exists() and dest.exists(): raise ValueError('Existen dos copias incompatibles.')
            existing=dest if dest.exists() else tmp
            prefix=existing.stat().st_size if existing.exists() else 0
            if prefix>size or (dest.exists() and prefix!=size): raise ValueError('Longitud de copia previa inválida.')
            if size-prefix>shutil.disk_usage(case).free: raise OSError('Espacio insuficiente para completar la copia.')
            expected,available=ewf.embedded_hashes(handle)
            hs={k:hashlib.new(k,usedforsecurity=False) for k in set(expected)|{'sha256'}};h=hs['sha256']
            if prefix:
                log(f'Verificando prefijo existente de {prefix:,} bytes…')
                with existing.open('rb') as f:
                    while pos<prefix:
                        E.check(cancel);n=min(CHUNK,prefix-pos);b=handle.read_buffer(n)
                        if len(b)!=n or f.read(n)!=b: raise IOError('El prefijo previo no coincide con la imagen E01.')
                        for digest in hs.values():digest.update(b)
                        pos+=n
            progress(pos,size)
            if not dest.exists():
                with tmp.open('ab' if tmp.exists() else 'xb') as f:
                    while pos<size:
                        E.check(cancel);n=min(CHUNK,size-pos);b=handle.read_buffer(n)
                        if not isinstance(b,bytes) or len(b)!=n: raise IOError('Lectura EWF incompleta.')
                        f.write(b);f.flush();os.fsync(f.fileno())
                        for digest in hs.values():digest.update(b)
                        pos+=n;progress(pos,size)
            E.check(cancel)
            if handle.read_buffer(1):raise IOError('Flujo superior al tamaño declarado.')
        finally:handle.close()
        verification={'disponibilidad':available,'esperados':expected,'calculados':{k:v.hexdigest() for k,v in hs.items()},'coinciden':all(hs[k].hexdigest()==v for k,v in expected.items()) if expected else None}
        if verification['coinciden'] is False:raise IOError('Digest interno EWF no coincide.')
        if ewf.series_on_disk(source)!=set(paths) or {str(p):E.sha256(p,cancel) for p in paths}!=initial:raise IOError('La serie EWF cambió durante la lectura.')
        if E.sha256(existing if dest.exists() else tmp,cancel)!=h.hexdigest():raise IOError('La copia RAW no coincide con el flujo.')
        E.check(cancel)
        if not dest.exists():tmp.rename(dest)
        E.end_case(case,'completo',bytes_salida=pos,bytes_reutilizados=prefix,sha256_salida=h.hexdigest(),origen_sin_cambios=True,hashes_internos=verification)
        return case
    except E.Cancelled:status='cancelado'
    except Exception as exc:error=str(exc);log(error)
    E.end_case(case,status,bytes_verificados=pos,bytes_reutilizados=prefix,error=error,origen_sin_cambios=False,nota='Copia provisional no validada; no exportar.')
    return case
