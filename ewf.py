"""E01 to RAW derivative via separately installed libewf Python bindings."""
import hashlib, shutil, stat, re
from contextlib import nullcontext
from pathlib import Path
import engine as E


def embedded_hashes(handle):
    """Read standard optional digests via pyewf's public API; no claim of authenticity."""
    getter=getattr(handle,'get_hash_value',None)
    if getter is None: return {},'API no disponible'
    found={}
    for label,algorithm,length in (('MD5','md5',32),('SHA1','sha1',40),('SHA256','sha256',64)):
        try: value=getter(label)
        except (KeyError,RuntimeError,ValueError,OSError): continue
        if value is None or value=='': continue
        if isinstance(value,bytes): value=value.decode('ascii')
        if not isinstance(value,str) or not re.fullmatch(r'[0-9a-fA-F]{'+str(length)+'}',value):
            raise ValueError('Digest interno EWF inválido: '+label)
        found[algorithm]=value.lower()
    return found,('presentes' if found else 'no disponibles')


def validate_segments(paths, source):
    """Check contiguous standard E01-series names; backend validates contents."""
    names=[p.name.casefold() for p in paths]
    if len(names)!=len(set(names)): raise ValueError('Nombres de segmentos EWF duplicados.')
    if any(p.stem.casefold()!=source.stem.casefold() for p in paths):
        raise ValueError('Segmentos EWF de distintas series.')
    # E01..E99 followed by EAA..EZZ, then FAA.. . libewf validates the
    # container itself; reject obvious gaps before opening a backend.
    def index(p):
        suffix=p.suffix.upper()
        if re.fullmatch(r'\.E[0-9]{2}',suffix): return int(suffix[2:])
        if re.fullmatch(r'\.[E-Z][A-Z]{2}',suffix):
            return 100+(ord(suffix[1])-ord('E'))*676+(ord(suffix[2])-65)*26+ord(suffix[3])-65
        raise ValueError('Extensión de segmento EWF no admitida: '+p.suffix)
    nums=[index(p) for p in paths]
    if nums!=list(range(1,len(nums)+1)): raise ValueError('Secuencia EWF incompleta o desordenada.')
    return 'numerica_verificada' if len(nums)<=99 else 'extendida_verificada' 


def series_on_disk(source):
    """Independent directory check: detect extra, duplicate or newly arrived segments."""
    candidates=[]
    for p in source.parent.iterdir():
        if p.stem.casefold()==source.stem.casefold() and re.fullmatch(r'\.(?:E[0-9]{2}|[E-Z][A-Z]{2})',p.suffix.upper()):
            st=p.lstat()
            if not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
                raise ValueError('Segmento EWF no regular.')
            candidates.append(p)
    if len({p.name.casefold() for p in candidates})!=len(candidates): raise ValueError('Nombres de segmentos EWF duplicados.')
    return {p.resolve(strict=True) for p in candidates}


def export(source, output, log=print, cancel=None, max_bytes=512*1024**3, backend=None, *, verify_only=False):
    source=Path(source).absolute()
    if source.is_symlink() or getattr(source.lstat(), "st_file_attributes", 0)&0x400:
        raise ValueError("No se siguen enlaces de segmentos EWF.")
    source=source.resolve(strict=True)
    if source.suffix.lower()!='.e01' or not source.is_file():
        raise ValueError('Selecciona el primer segmento E01 de una imagen local.')
    E.separate(source,output)
    if backend is None:
        try: import pyewf as backend
        except ImportError as exc: raise RuntimeError('Falta pyewf (libewf). Consulta el manual; es una dependencia opcional.') from exc
    raw_paths=tuple(Path(p).absolute() for p in backend.glob(str(source)))
    for p in raw_paths:
        st=p.lstat()
        if not stat.S_ISREG(st.st_mode) or getattr(st,"st_file_attributes",0)&0x400:
            raise ValueError("No se siguen enlaces ni segmentos especiales EWF.")
    paths=tuple(p.resolve(strict=True) for p in raw_paths)
    if not paths or paths[0]!=source or len(set(paths))!=len(paths): raise ValueError('Segmentos EWF inválidos.')
    for p in paths:
        E.separate(p,output)
        if p.parent!=source.parent or not stat.S_ISREG(p.stat().st_mode): raise ValueError('Segmento no regular o fuera de la carpeta de origen.')
    sequence=validate_segments(paths,source)
    case=E.new_case(output,'ewf_verificar' if verify_only else 'ewf_a_raw',source); tmp=case/'imagen.raw.part'; dest=case/'imagen.raw'
    before={}; written=0; verification={}
    try:
        for p in paths:
            E.check(cancel); before[str(p)]=E.sha256(p,cancel)
        E.jsonwrite(case/'segmentos_iniciales.json',before)
        E.jsonwrite(case/'serie_ewf.json',{'orden':[p.name for p in paths],'validacion':sequence})
        handle=backend.handle(); handle.open([str(p) for p in paths])
        try:
            size=int(handle.get_media_size())
            if size<=0 or size>max_bytes or (not verify_only and size>shutil.disk_usage(case).free): raise ValueError('Tamaño EWF excede el espacio disponible o el límite de 512 GiB.')
            expected,available=embedded_hashes(handle)
            hs={k:hashlib.new(k,usedforsecurity=False) for k in set(expected)|{'sha256'}}
            h=hs['sha256']; log(f'EWF: {len(paths)} segmentos, {size:,} bytes lógicos.')
            with (nullcontext(None) if verify_only else tmp.open('xb')) as f:
                while written<size:
                    E.check(cancel); n=min(4*E.MIB,size-written); b=handle.read_buffer(n)
                    if not isinstance(b,bytes) or len(b)!=n: raise IOError('Lectura EWF incompleta.')
                    if f is not None: f.write(b)
                    written+=n
                    for digest in hs.values(): digest.update(b)
                    if written%(64*E.MIB)==0 or written==size: log(f'EWF: {written:,}/{size:,} bytes')
                if handle.read_buffer(1): raise IOError('Longitud EWF superior a la declarada.')
        finally: handle.close()
        verification={'disponibilidad':available,'esperados':expected,'calculados':{k:v.hexdigest() for k,v in hs.items()},'coinciden':all(hs[k].hexdigest()==v for k,v in expected.items()) if expected else None}
        E.jsonwrite(case/'hashes_internos_ewf.json',verification)
        if verification['coinciden'] is False: raise IOError('El flujo exportado no coincide con el digest interno EWF.')
        if series_on_disk(source)!=set(paths): raise IOError('La serie EWF en disco no coincide con la serie abierta; segmentos omitidos o añadidos.')
        after={str(p):E.sha256(p,cancel) for p in paths}; E.jsonwrite(case/'segmentos_finales.json',after)
        if before!=after: raise IOError('Los segmentos originales cambiaron durante la lectura.')
        if verify_only:
            E.check(cancel)
            status='completo' if expected else 'completo_sin_digest_interno'
            E.end_case(case,status,bytes_leidos=written,sha256_flujo=h.hexdigest(),origen_sin_cambios=True,segmentos=len(paths),hashes_internos=verification,exportado=False,nota='Verificación local del flujo lógico y de los segmentos; sin exportar RAW. Un digest coincidente no prueba autenticidad.')
            return case
        digest=E.sha256(tmp,cancel)
        if digest!=h.hexdigest(): raise IOError('La copia RAW no coincide con el flujo exportado.')
        E.check(cancel); tmp.rename(dest)
        E.end_case(case,'completo',bytes_salida=written,sha256_salida=digest,origen_sin_cambios=True,segmentos=len(paths),hashes_internos=verification,nota='Compara digests internos disponibles; no verifica autenticidad. Si no existen, solo se verifica el flujo exportado y los contenedores.')
        return case
    except E.Cancelled:
        tmp.unlink(missing_ok=True); E.end_case(case,'cancelado',bytes_leidos=written); return case
    except Exception as exc:
        tmp.unlink(missing_ok=True); E.end_case(case,'error',error=str(exc),bytes_leidos=written); raise RuntimeError(f'{exc}. Caso: {case}') from exc


def verify(source, output, log=print, cancel=None, max_bytes=512*1024**3, backend=None):
    """Verify the complete logical stream without persisting recovered content."""
    return export(source,output,log,cancel,max_bytes,backend,verify_only=True)
