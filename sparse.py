"""Read-only Android sparse input to a new RAW derivative, original implementation."""
import struct, zlib, shutil
from pathlib import Path
import engine as E

MAGIC=0xed26ff3a

def exact(f,n):
    b=f.read(n)
    if len(b)!=n: raise ValueError('Imagen sparse truncada.')
    return b

def header(f):
    magic,major,minor,fh,ch,block,blocks,chunks,crc=struct.unpack('<I4H4I',exact(f,28))
    if magic!=MAGIC or major!=1 or fh<28 or ch<12 or not block or block%4 or not chunks: raise ValueError('Cabecera sparse no compatible.')
    exact(f,fh-28)
    return block,blocks,chunks,ch,crc

def expand(source,output,log=print,cancel=None,max_bytes=256*1024**3):
    source=Path(source).resolve(); E.separate(source,output)
    if not source.is_file(): raise ValueError('Selecciona una imagen sparse.')
    case=E.new_case(output,'android_sparse',source); tmp=case/'expandida.raw.part'; dest=case/'expandida.raw'
    try:
        digest=E.sha256(source,cancel); holes=[]; crc=0; written=0; checks=0
        with source.open('rb') as f:
            block,blocks,chunks,ch,expected=header(f); size=block*blocks
            if size>max_bytes or size>shutil.disk_usage(case).free: raise ValueError('Tamaño expandido supera el límite de 256 GiB o el espacio disponible.')
            log(f'Imagen expandida: {size:,} bytes, {chunks:,} chunks.')
            with tmp.open('xb') as out:
                for i in range(chunks):
                    E.check(cancel); kind,_,count,total=struct.unpack('<HHII',exact(f,12)); exact(f,ch-12)
                    n=count*block
                    if written+n>size: raise ValueError('Chunk fuera del tamaño declarado.')
                    payload=total-ch
                    if kind==0xcac4:
                        if count or payload!=4: raise ValueError('Chunk CRC inválido.')
                        if struct.unpack('<I',exact(f,4))[0]!=crc: raise ValueError('CRC de chunk incorrecto.')
                        checks+=1; continue
                    if n<=0: raise ValueError('Chunk vacío.')
                    if kind==0xcac1 and payload==n: fill=None
                    elif kind==0xcac2 and payload==4: fill=exact(f,4)
                    elif kind==0xcac3 and payload==0: fill=b'\0'*4; holes.append({'offset':written,'bytes':n,'nota':'DONT_CARE representado con ceros; datos originales desconocidos.'})
                    else: raise ValueError('Tipo o longitud de chunk inválidos.')
                    left=n
                    while left:
                        E.check(cancel); take=min(left,1024*1024); data=exact(f,take) if fill is None else fill*(take//4)
                        out.write(data); crc=zlib.crc32(data,crc); left-=take; written+=take
                if written!=size or f.read(1): raise ValueError('Tamaño final incoherente o datos sobrantes.')
                if expected and expected!=crc: raise ValueError('CRC de imagen incorrecto.')
        after=E.sha256(source,cancel)
        if after!=digest: raise ValueError('La fuente cambió durante el análisis.')
        dh=E.sha256(tmp,cancel); E.jsonwrite(case/'sparse.json',{'bytes':size,'bloque':block,'chunks':chunks,'crc32':f'{crc:08x}','crc_cabecera_verificado':bool(expected),'checks_crc':checks,'rangos_desconocidos':holes}); tmp.rename(dest)
        E.end_case(case,'completo',sha256_inicial=digest,sha256_final=after,sha256_salida=dh,origen_sin_cambios=True,derivado_no_imagen_fisica=True); return case
    except E.Cancelled:
        tmp.unlink(missing_ok=True); E.end_case(case,'cancelado'); return case
    except Exception as e:
        tmp.unlink(missing_ok=True); E.end_case(case,'error',error=str(e)); raise
