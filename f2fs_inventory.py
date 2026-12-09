"""Bounded, read-only F2FS table diagnostics; never interpret a shadow as active.
Original implementation based on documented on-disk field sizes. No node/data export.
"""
import csv
import zlib
from pathlib import Path
import engine as E
import evidence
from fs_metadata import f2fs_details

BLOCK = 4096
SEG = 512
MAX_BLOCKS = 4096
FIELDS = ('tabla','bloque_relativo','bloque_fisico','entradas','vacias','coherentes','inconsistentes','reservadas','bits_validos','copia_segun_checkpoint')


# Standard 4 KiB checkpoints. Independently implemented from public format.
def crc32_raw(data):
    return zlib.crc32(data, 0xf2f52010 ^ 0xffffffff) ^ 0xffffffff


def checkpoint_header(data, max_main):
    if len(data) != BLOCK:
        raise ValueError('Checkpoint truncado.')
    def u(off,n=4): return int.from_bytes(data[off:off+n],'little')
    checkoff=u(164)
    if checkoff != BLOCK-4:
        raise ValueError('Ubicación CRC de checkpoint no admitida.')
    if crc32_raw(data[:checkoff]) != u(checkoff):
        raise ValueError('CRC32 de checkpoint incorrecto.')
    n, summary, user, valid = u(136),u(140),u(8,8),u(16,8)
    if not 3<=n<=SEG or not 1<=summary<n-1 or not 0<user<=max_main or valid>user or u(148)>u(144):
        raise ValueError('Contadores o longitud de checkpoint incoherentes.')
    return dict(version=u(0,8),bloques_paquete=n,inicio_resumen=summary,
                bloques_usuario=user,bloques_validos=valid,flags=u(132),
                bytes_sit=u(156),bytes_nat=u(160),nodos_validos=u(144),inodos_validos=u(148),crc32=hex(u(checkoff)))


def checkpoints(f,offset,sb):
    addr=sb['direcciones_bloques']['checkpoint']; segs=sb['segmentos']; results=[]; data_by_copy={}
    def read_block(n):
        f.seek(offset+n*BLOCK);return f.read(BLOCK)
    for i in range(2):
        p=addr+i*SEG; item={'copia':i,'bloque_fisico':p,'valida':False}; results.append(item)
        try:
            first=read_block(p); head=checkpoint_header(first,segs['principal']*SEG)
            last=read_block(p+head['bloques_paquete']-1)
            tail=checkpoint_header(last,segs['principal']*SEG)
            if first!=last: raise ValueError('Cabeceras inicial y final no coinciden.')
            item.update(head,valida=True); data_by_copy[i]=first
        except ValueError as exc: item['error']=str(exc)
    valid=[i for i in results if i['valida']]; chosen=None; reason='ninguna copia válida'
    if len(valid)==1: chosen=valid[0];reason='única copia con cabeceras y CRC válidos'
    elif len(valid)==2:
        a,b=valid; delta=(a['version']-b['version'])&((1<<64)-1)
        if delta==0:
            if data_by_copy[0]==data_by_copy[1]: chosen=a;reason='misma versión y cabecera idéntica'
            else: reason='misma versión con cabeceras diferentes'
        elif delta==(1<<63): reason='orden de versiones ambiguo'
        else: chosen=a if delta<(1<<63) else b;reason='versión más reciente por contador modular'
    report=dict(copias=results,copia_elegida=chosen['copia'] if chosen else None,criterio=reason,
                alcance='Validación de cabeceras y CRC; no verifica todos los bloques del paquete ni journal.')
    bitmaps={}
    if chosen:
        payload=[]
        for pos in (1024,5120):
            f.seek(offset+pos+1664); b=f.read(4)
            payload.append(int.from_bytes(b,'little') if len(b)==4 else None)
        raw=data_by_copy[chosen['copia']]; ns,nn=chosen['bytes_sit'],chosen['bytes_nat']
        expected_s=segs['SIT']*SEG//16; expected_n=segs['NAT']*SEG//16
        if payload==[0,0] and not chosen['flags']&0x400 and ns==expected_s and nn==expected_n and 192+ns+nn<=BLOCK-4:
            bitmaps={'SIT':raw[192:192+ns],'NAT':raw[192+ns:192+ns+nn]}
        report['mapas_version']='leidos' if bitmaps else 'formato no admitido o tamaños incoherentes'
    return report,bitmaps


def copy_label(table,relative,total,bitmaps):
    if table not in bitmaps:return 'indeterminada'
    if table=='NAT':
        group,within=divmod(relative,SEG); index=(group//2)*SEG+within; copy=group%2
    else:
        copy,index=divmod(relative,total//2)
    bitmap=bitmaps[table]; selected=(bitmap[index//8]>>(7-index%8))&1
    return 'seleccionada_por_bitmap' if copy==selected else 'sombra_segun_bitmap'


def summarize_nat(data, main_start, main_end):
    if len(data) != BLOCK:
        raise ValueError('Bloque NAT truncado.')
    counts = dict(entradas=BLOCK//9,vacias=0,coherentes=0,inconsistentes=0,reservadas=0,bits_validos=0)
    for p in range(0, (BLOCK//9)*9, 9):
        ino = int.from_bytes(data[p+1:p+5], 'little')
        addr = int.from_bytes(data[p+5:p+9], 'little')
        if addr == 0:
            counts['vacias'] += 1
        elif addr in (0xffffffff,0xfffffffe):
            counts['reservadas'] += 1
        elif ino and main_start <= addr < main_end:
            counts['coherentes'] += 1
        else:
            counts['inconsistentes'] += 1
    return counts


def summarize_sit(data):
    if len(data) != BLOCK:
        raise ValueError('Bloque SIT truncado.')
    counts = dict(entradas=BLOCK//74,vacias=0,coherentes=0,inconsistentes=0,reservadas=0,bits_validos=0)
    for p in range(0,(BLOCK//74)*74,74):
        n = int.from_bytes(data[p:p+2], 'little') & 1023
        bits = sum(x.bit_count() for x in data[p+2:p+66])
        counts['bits_validos'] += bits
        if n != bits or n > SEG:
            counts['inconsistentes'] += 1
        elif not any(data[p:p+74]):
            counts['vacias'] += 1
        else:
            counts['coherentes'] += 1
    return counts


def inspect(f, offset, length, emit, start=0, limit=MAX_BLOCKS, cancel=None, log=lambda _:None):
    if not 0<=offset<length or offset%512 or not 0<=start or not 1<=limit<=MAX_BLOCKS:
        raise ValueError('Offset o rango de bloques inválido.')
    E.check(cancel)
    geometry=f2fs_details(f,offset,length)
    if not geometry or not geometry['copias_geometria_coincidente']:
        raise ValueError('Se requieren dos superbloques F2FS coincidentes.')
    sb=geometry['superbloque_primario']
    if not sb['geometria_coherente']:
        raise ValueError('Geometría F2FS incoherente o truncada.')
    addresses=sb['direcciones_bloques']; segs=sb['segmentos']
    if segs['checkpoint']<2 or any(segs[k]<2 or segs[k]%2 for k in ('NAT','SIT')) or not segs['principal']:
        raise ValueError('Geometría de tablas duplicadas no admitida.')
    cp,bitmaps=checkpoints(f,offset,sb)
    totals={k:{'bloques_totales':segs[k]*SEG,'bloques_leidos':0,'entradas_inconsistentes':0} for k in ('NAT','SIT')}
    total=sum(v['bloques_totales'] for v in totals.values())
    if start>=total: raise ValueError('Bloque inicial fuera de las tablas.')
    stop=min(total,start+limit); pos=start
    while pos<stop:
        E.check(cancel)
        table='NAT' if pos<totals['NAT']['bloques_totales'] else 'SIT'
        relative=pos if table=='NAT' else pos-totals['NAT']['bloques_totales']
        physical=addresses[table]+relative
        f.seek(offset+physical*BLOCK); data=f.read(BLOCK)
        counts=summarize_nat(data,addresses['principal'],addresses['principal']+segs['principal']*SEG) if table=='NAT' else summarize_sit(data)
        emit(dict(tabla=table,bloque_relativo=relative,bloque_fisico=physical,copia_segun_checkpoint=copy_label(table,relative,totals[table]['bloques_totales'],bitmaps),**counts))
        totals[table]['bloques_leidos']+=1; totals[table]['entradas_inconsistentes']+=counts['inconsistentes']
        pos+=1
        if pos%256==0: log(f'F2FS: bloque {pos} de {total} en tablas físicas.')
    return dict(geometria=geometry,tablas=totals,bloques_totales=total,bloque_inicial=start,siguiente_bloque=pos,completo=(start==0 and pos==total),checkpoint_validado=cp['copia_elegida'] is not None,checkpoint=cp,journal_validado=False)


def run(source, output, offset=0, start=0, limit=MAX_BLOCKS, log=print, cancel=None):
    p=Path(source).absolute(); p=evidence.local_file(p.parent,p.name); E.separate(p,output); E.check(cancel)
    case=E.new_case(output,'f2fs_tablas',p); temp=case/'provisional.csv'
    r={'estado':'en_proceso','offset_particion_bytes':offset,'advertencia':'Diagnóstico físico de ambas copias NAT/SIT. Compara cabeceras de checkpoint y mapas de versión compatibles. Sin CRC de superbloque ni journal, no determina asignación actual o borrado. No exporta nodos ni contenido.'}
    try:
        r['sha256_origen_inicial']=E.sha256(p,cancel)
        with p.open('rb') as f,temp.open('x',encoding='utf-8-sig',newline='') as o:
            w=csv.DictWriter(o,fieldnames=FIELDS); w.writeheader()
            r.update(inspect(f,offset,p.stat().st_size,w.writerow,start,limit,cancel,log))
        r['sha256_origen_final']=E.sha256(p,cancel)
        if r['sha256_origen_inicial']!=r['sha256_origen_final']: raise ValueError('El origen cambió durante el diagnóstico.')
        r['sha256_csv']=E.sha256(temp,cancel); temp.rename(case/'tablas_f2fs.csv')
        r['estado']='completo' if r['completo'] else 'parcial'; E.end_case(case,r['estado']); log('Diagnóstico F2FS: '+r['estado'])
    except E.Cancelled: r['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as exc: r.update(estado='error',error=str(exc)); E.end_case(case,'error',error=str(exc)); log(str(exc))
    finally: temp.unlink(missing_ok=True); E.jsonwrite(case/'diagnostico_f2fs.json',r)
    return case
