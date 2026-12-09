"""Reassemble explicitly grouped fMP4 media segments, with strict structural checks.
No guessed headers, missing bytes or proof of common provenance.
"""
import struct, hashlib
from pathlib import Path
import engine as E
import evidence
import video_lab as V

LIMIT=1024**3

def boxes(f,start,end):
    pos=start
    for _ in range(100000):
        if pos==end:return
        if end-pos<8:raise ValueError('Caja ISO BMFF truncada.')
        f.seek(pos); n,k=struct.unpack('>I4s',f.read(8)); h=8
        if n==1:
            if end-pos<16:raise ValueError('Cabecera extendida truncada.')
            n=struct.unpack('>Q',f.read(8))[0]; h=16
        if n<h or n>end-pos:raise ValueError('Tamaño de caja inválido o indeterminado.')
        yield k,pos+h,pos+n
        pos+=n
    raise ValueError('Demasiadas cajas.')

def inspect(p,init=False):
    size=p.stat().st_size
    if not 8<=size<=LIMIT:raise ValueError('Tamaño de segmento fuera del límite.')
    with p.open('rb') as f:
        return inspect_range(f,0,size,init)

def inspect_range(f,start,end,init=False):
    if not 8<=end-start<=LIMIT:raise ValueError('Tamaño de segmento fuera del límite.')
    top=list(boxes(f,start,end)); types=[x[0] for x in top]
    if init:
        if types!=[b'ftyp',b'moov']:raise ValueError('Se requiere init.mp4 con ftyp y moov únicamente.')
        _,a,b=top[1]
        if b'mvex' not in [k for k,_,_ in boxes(f,a,b)]:raise ValueError('Cabecera no preparada para fragmentos.')
        return None
    if types not in ([b'moof',b'mdat'],[b'styp',b'moof',b'mdat']):raise ValueError('Cada segmento debe contener un moof seguido de un mdat.')
    _,a,b=next(x for x in top if x[0]==b'moof')
    children=list(boxes(f,a,b)); heads=[x for x in children if x[0]==b'mfhd']; trafs=[x for x in children if x[0]==b'traf']
    if len(heads)!=1 or not trafs:raise ValueError('Fragmento sin secuencia o pistas.')
    _,a,b=heads[0]; f.seek(a)
    if b-a!=8 or f.read(4)!=bytes(4):raise ValueError('mfhd inválido.')
    seq=struct.unpack('>I',f.read(4))[0]
    for _,a,b in trafs:
        sub=list(boxes(f,a,b)); tfhd=[x for x in sub if x[0]==b'tfhd']
        if len(tfhd)!=1 or not any(k==b'trun' for k,_,_ in sub):raise ValueError('Pista sin tfhd/trun.')
        _,a,b=tfhd[0]; f.seek(a)
        if b-a<8:raise ValueError('tfhd truncado.')
        flags=int.from_bytes(f.read(4),'big')
        # Restrict to relative addressing; absolute file offsets cannot safely be moved.
        if flags&1 or not flags&0x020000:raise ValueError('El fragmento usa direccionamiento no compatible.')
    return seq

def assemble(root,output,config=None,cancel=None,log=print):
    root=Path(root).resolve(strict=True); E.separate(root,output); E.check(cancel)
    init=evidence.local_file(root,'init.mp4'); inspect(init,True)
    parts=[]
    for p in root.iterdir():
        E.check(cancel)
        if p.suffix.lower() not in ('.m4s','.mp4') or p.name=='init.mp4':continue
        if len(parts)>=4096:raise ValueError('Máximo 4096 segmentos.')
        p=evidence.local_file(root,p.name); parts.append((inspect(p),p))
    parts.sort(key=lambda x:x[0]); seq=[n for n,_ in parts]
    if not seq or any(b!=a+1 for a,b in zip(seq,seq[1:])):raise ValueError('Secuencias duplicadas o con huecos; no se mezclan ni se inventan segmentos.')
    ordered=[init]+[p for _,p in parts]
    if sum(p.stat().st_size for p in ordered)>LIMIT:raise ValueError('Límite de 1 GiB por reconstrucción.')
    case=E.new_case(output,'ensamblado_fmp4',root); temp=case/'provisional.mp4'; report={'estado':'en_proceso','segmentos':[],'advertencia':'Agrupación de un mismo origen declarada por el usuario. Secuencia y decodificación no prueban identidad ni recuperación completa.'}
    try:
        with temp.open('xb') as out:
            for p in ordered:
                E.check(cancel); h=E.sha256(p,cancel); off=out.tell(); copied=hashlib.sha256()
                with p.open('rb') as f:
                    while b:=f.read(1024*1024):
                        E.check(cancel)
                        if out.tell()+len(b)>LIMIT:raise ValueError('Límite de tamaño.')
                        out.write(b); copied.update(b)
                if copied.hexdigest()!=h:raise ValueError('La copia del segmento no coincide con el hash inicial.')
                report['segmentos'].append({'archivo':p.name,'offset':off,'bytes':out.tell()-off,'sha256':h})
        cmd=[*V.ffargs(config),'-xerror','-progress','pipe:1','-nostats','-protocol_whitelist','file','-f','mov','-i',str(temp),'-map','0:v:0','-map','0:a?','-sn','-dn','-f','null','-']
        code,progress,err=V.run(cmd,cancel,120); report['avisos']=err[-16000:]
        counts=[int(l.split('=',1)[1]) for l in progress.splitlines() if l.startswith('frame=') and l.split('=',1)[1].strip().isdigit()]
        if code or not counts or max(counts)<=0:raise ValueError('El resultado no superó la decodificación estricta.')
        for p,r in zip(ordered,report['segmentos']):
            if E.sha256(p,cancel)!=r['sha256']:raise ValueError('Cambió el origen durante el proceso.')
        report.update(sha256=E.sha256(temp,cancel),fotogramas=max(counts),secuencias=seq,estado='derivado_decodificable',archivo='ensamblado.mp4'); temp.rename(case/'ensamblado.mp4'); E.end_case(case,'completo'); log('Segmentos ensamblados y decodificados: '+str(len(parts)))
    except E.Cancelled:report['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as ex:report.update(estado='error',error=str(ex)); E.end_case(case,'error',error=str(ex)); log(str(ex))
    finally:temp.unlink(missing_ok=True); E.jsonwrite(case/'fragmentos.json',report)
    return case
