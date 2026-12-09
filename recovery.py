"""Explicit range reconstruction and optional local media probing."""
import hashlib, json, os, shutil, subprocess, time
from pathlib import Path
import engine as E
from images import SplitImage

def ranges_parse(text):
    out=[]
    for line in text.splitlines():
        if not line.strip(): continue
        fields=line.split(',')
        if len(fields)!=2: raise ValueError('Cada línea: offset,longitud (decimal o 0x).')
        out.append(tuple(int(x.strip(),16 if x.strip().lower().startswith('0x') else 10) for x in fields))
    if not out or len(out)>10000: raise ValueError('Se requieren 1 a 10000 rangos.')
    return out

def reconstruct(source,output,ranges,log=print,cancel=None):
    if isinstance(source,SplitImage):
        for p in source.parts: E.separate(p,output)
    else: source=Path(source).resolve(); E.separate(source,output)
    size=source.stat().st_size
    if not source.is_file() or not ranges or len(ranges)>10000 or any(a<0 or n<=0 or a+n>size for a,n in ranges): raise ValueError('Rangos fuera de la imagen.')
    ordered=sorted(ranges)
    if any(a+n>b for (a,n),(b,m) in zip(ordered,ordered[1:])): raise ValueError('Los rangos no pueden solaparse.')
    case=E.new_case(output,'reconstruccion_manual',source); dest=case/'reconstruido.bin'; tmp=case/'reconstruido.parcial'
    try:
        h=E.sha256(source,cancel); total=sum(n for _,n in ranges)
        if shutil.disk_usage(case).free<total: raise OSError('Espacio insuficiente para la reconstrucción.')
        digest=hashlib.sha256(); rows=[]; pos=0
        with source.open('rb') as src,tmp.open('xb') as out:
            for a,n in ranges:
                src.seek(a); left=n; frag=hashlib.sha256()
                while left:
                    E.check(cancel); b=src.read(min(E.MIB,left))
                    if not b: raise IOError('Lectura incompleta')
                    out.write(b); frag.update(b); digest.update(b); left-=len(b)
                rows.append({'offset_origen':a,'bytes':n,'offset_salida':pos,'sha256':frag.hexdigest()}); pos+=n
        final=E.sha256(source,cancel); actual=E.sha256(tmp,cancel)
        if actual!=digest.hexdigest(): raise IOError('Hash de salida no coincide')
        tmp.rename(dest); E.jsonwrite(case/'rangos.json',rows); E.end_case(case,'completo' if h==final else 'origen_modificado',sha256_inicial=h,sha256_final=final,origen_sin_cambios=h==final,sha256_salida=actual,bytes_salida=total,nota='Orden proporcionado por operador; no demuestra que los fragmentos pertenezcan al mismo archivo.')
        log(f'Reconstrucción de {len(rows)} rangos: {total} bytes.'); return case
    except E.Cancelled: tmp.unlink(missing_ok=True); E.end_case(case,'cancelado'); return case
    except Exception as exc: tmp.unlink(missing_ok=True); E.end_case(case,'error',error=str(exc)); raise

def probe_media(source,output,program,log=print,cancel=None):
    source=Path(source).resolve(); E.separate(source,output)
    if not source.is_file(): raise ValueError('Selecciona un archivo multimedia local.')
    # Run separately installed ffprobe; restrict allowed protocols to local file.
    program=shutil.which(program) or (str(Path(program).resolve()) if Path(program).is_file() else None)
    if not program: raise ValueError('No se encuentra ffprobe.')
    case=E.new_case(output,'validacion_multimedia',source)
    try:
        h=E.sha256(source,cancel)
        cmd=[program,'-v','error','-protocol_whitelist','file','-show_format','-show_streams','-of','json','-i',str(source)]
        with (case/'ffprobe.json').open('wb') as out,(case/'ffprobe.stderr.txt').open('wb') as err:
            p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=err,shell=False); start=time.monotonic()
            try:
                while p.poll() is None:
                    E.check(cancel)
                    if time.monotonic()-start>120: raise TimeoutError('ffprobe excedió 120 segundos')
                    time.sleep(.1)
            finally:
                if p.poll() is None:
                    p.kill(); p.wait()
        try: data=json.loads((case/'ffprobe.json').read_text(encoding='utf-8'))
        except (ValueError,UnicodeError): data={}
        streams=data.get('streams',[]); recognized=p.returncode==0 and bool(streams)
        final=E.sha256(source,cancel); E.end_case(case,'origen_modificado' if h!=final else ('completo' if recognized else 'completo_con_errores'),sha256_inicial=h,sha256_final=final,origen_sin_cambios=h==final,codigo_ffprobe=p.returncode,flujos=len(streams),estructura_reconocida=recognized,nota='No valida decodificación completa ni origen histórico.'); log(f'Flujos reconocidos: {len(streams)}'); return case
    except E.Cancelled: E.end_case(case,'cancelado'); return case
    except Exception as exc: E.end_case(case,'error',error=str(exc)); raise
