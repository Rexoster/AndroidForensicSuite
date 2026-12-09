"""Offline SQLite page and WAL inspection; original implementation from public file-format spec.
https://www.sqlite.org/fileformat2.html . No SQL execution or source writes here.
"""
import json, struct, math
from pathlib import Path


def checksum(data, order, seed=(0,0)):
    if len(data)%8: raise ValueError('Longitud checksum inválida')
    a,b=seed
    for x,y in struct.iter_unpack(order+'II',data):
        a=(a+x+b)&0xffffffff; b=(b+y+a)&0xffffffff
    return a,b


def varint(data, pos, end):
    v=0
    for i in range(9):
        if pos>=end: raise ValueError('Varint truncado')
        c=data[pos]; pos+=1
        if i==8: return (v<<8)|c,pos
        v=(v<<7)|(c&127)
        if c<128: return v,pos
    raise ValueError('Varint inválido')


def record(data, encoding):
    end=len(data); head,p=varint(data,0,end)
    if not p<=head<=end: raise ValueError('Cabecera de registro inválida')
    types=[]
    while p<head:
        t,p=varint(data,p,head); types.append(t)
        if len(types)>2000: raise ValueError('Demasiadas columnas')
    if not types: raise ValueError('Registro vacío')
    p=head; values=[]
    for t in types:
        if t in (10,11): raise ValueError('Tipo reservado')
        n=(0,1,2,3,4,6,8,8,0,0)[t] if t<10 else (t-12)//2
        if n>end-p: raise ValueError('Valor truncado')
        b=data[p:p+n]; p+=n
        if t==0: v=None
        elif 1<=t<=6: v=int.from_bytes(b,'big',signed=True)
        elif t==7:
            v=struct.unpack('>d',b)[0]
            if not math.isfinite(v): v={'real_no_finito':str(v)}
        elif t in (8,9): v=t-8
        elif t%2: v=b.decode(encoding,errors='strict')
        else: v={'blob_bytes':n,'hex_prefijo':b[:4096].hex(),'truncado':n>4096}
        values.append(v)
    if p!=end: raise ValueError('Longitud de registro inconsistente')
    return values


def leaf_records(page, number, usable, encoding):
    """Recognizable rowid table leaf cells with entirely local payload only."""
    h=100 if number==1 else 0
    if usable<h+8 or page[h]!=13: return
    count=int.from_bytes(page[h+3:h+5],'big'); start=int.from_bytes(page[h+5:h+7],'big') or 65536
    ptrend=h+8+2*count
    if not ptrend<=start<=usable: return
    offsets=[int.from_bytes(page[p:p+2],'big') for p in range(h+8,ptrend,2)]
    if len(set(offsets))!=len(offsets) or any(not start<=x<usable for x in offsets): return
    ordered=sorted(offsets)
    for i,off in enumerate(ordered):
        end=ordered[i+1] if i+1<len(ordered) else usable
        try:
            size,p=varint(page,off,end); rowid,p=varint(page,p,end)
            if not 0<size<=usable-35 or p+size>end: continue # overflow is not guessed
            if rowid>=1<<63: rowid-=1<<64
            values=record(page[p:p+size],encoding)
        except (ValueError,UnicodeError,struct.error): continue
        yield off,rowid,values


def freelist(f, h, page, usable, total, check, cap):
    trunk=int.from_bytes(h[32:36],'big'); expected=int.from_bytes(h[36:40],'big'); seen=set(); leaves=[]
    if expected>min(total,cap): raise ValueError('Freelist supera límite o tamaño de archivo')
    while trunk:
        check()
        if not 2<=trunk<=total or trunk in seen or len(seen)>=expected: raise ValueError('Cadena freelist inválida')
        seen.add(trunk); f.seek((trunk-1)*page); d=f.read(page)
        if len(d)!=page: raise ValueError('Trunk truncado')
        nxt,n=struct.unpack_from('>II',d)
        if n>(usable-8)//4 or len(seen)+n>expected: raise ValueError('Conteo freelist inválido')
        for i in range(n):
            leaf=struct.unpack_from('>I',d,8+i*4)[0]
            if not 2<=leaf<=total or leaf in seen: raise ValueError('Página freelist inválida o repetida')
            seen.add(leaf); leaves.append(leaf)
        trunk=nxt
    if len(seen)!=expected: raise ValueError('Conteo freelist inconsistente')
    return leaves


def wal_index(f, page, check, cap):
    result={'cabecera_valida':False,'frames_validos':0,'ultimo_commit':0,'estado':'sin_cabecera_valida'}; frames=[]
    h=f.read(32)
    if len(h)!=32: return result,frames
    magic,version,ps=struct.unpack_from('>III',h)
    if magic not in (0x377f0682,0x377f0683) or version!=3007000 or ps!=page: return result,frames
    order='<' if magic==0x377f0682 else '>'; ck=checksum(h[:24],order)
    if ck!=struct.unpack_from('>II',h,24): return result,frames
    result.update(cabecera_valida=True,estado='fin_archivo')
    while len(frames)<cap:
        check(); offset=f.tell(); fh=f.read(24)
        if not fh: break
        d=f.read(page)
        if len(fh)!=24 or len(d)!=page: result['estado']='cola_truncada'; break
        num,commit=struct.unpack_from('>II',fh)
        if not num or fh[8:16]!=h[16:24]: result['estado']='sal_o_pagina_invalida'; break
        ck=checksum(d,order,checksum(fh[:8],order,ck))
        if ck!=struct.unpack_from('>II',fh,16): result['estado']='checksum_invalido'; break
        frames.append((offset,num,commit))
        if commit: result['ultimo_commit']=len(frames)
    else: result['estado']='limite_frames'
    result['frames_validos']=len(frames); return result,frames


def analyze(db, dest, cancel=None, max_pages=100000, max_records=20000):
    import engine as E
    check=lambda:E.check(cancel)
    db=Path(db); dest=Path(dest); dest.mkdir(parents=True,exist_ok=True)
    result={'registros':0,'freelist_paginas':0,'wal':None,'notas':[], 'limite_registros':max_records}
    wal=Path(str(db)+'-wal')
    with db.open('rb') as f,(dest/'registros_historicos.jsonl').open('w',encoding='utf-8') as out:
        h=f.read(100)
        if len(h)!=100 or h[:16]!=b'SQLite format 3\x00': raise ValueError('Cabecera SQLite inválida')
        page=int.from_bytes(h[16:18],'big'); page=65536 if page==1 else page
        if page<512 or page>65536 or page&(page-1) or page-h[20]<480: raise ValueError('Tamaño de página inválido')
        usable=page-h[20]; total=db.stat().st_size//page
        enc={1:'utf-8',2:'utf-16-le',3:'utf-16-be'}.get(int.from_bytes(h[56:60],'big'))
        if enc is None: result['notas'].append('Codificación no reconocida en la DB base; páginas libres no decodificadas.')
        def emit(data,num,base,kind,frame=None):
            if enc is None: return
            for off,rid,values in leaf_records(data,num,usable,enc):
                check()
                if result['registros']>=max_records: break
                out.write(json.dumps({'fuente':kind,'pagina':num,'offset':base+off,'frame':frame,'rowid':rid,'valores':values,'tabla':None,'eliminacion_confirmada':False},ensure_ascii=False,allow_nan=False)+'\n'); result['registros']+=1
        try: leaves=freelist(f,h,page,usable,total,check,max_pages)
        except ValueError as exc: leaves=[]; result['notas'].append(str(exc))
        result['freelist_paginas']=len(leaves)
        for p in leaves:
            check()
            if result['registros']>=max_records: break
            base=(p-1)*page; f.seek(base); emit(f.read(page),p,base,'freelist_candidato')
        if wal.is_file() and not wal.is_symlink():
            with wal.open('rb') as wf:
                info,frames=wal_index(wf,page,check,max_pages); result['wal']=info
                last=info['ultimo_commit']; latest={}; final_size=frames[last-1][2] if last else 0
                for i,(_,p,_) in enumerate(frames[:last],1): latest[p]=i
                if enc is None and 1 in latest:
                    wf.seek(frames[latest[1]-1][0]+24); ph=wf.read(page)
                    if ph[:16]==b'SQLite format 3\x00' and ph[16:18]==h[16:18] and ph[20]==h[20]:
                        enc={1:'utf-8',2:'utf-16-le',3:'utf-16-be'}.get(int.from_bytes(ph[56:60],'big'))
                        if enc: result['notas'].append('Codificación WAL tomada de página 1 del último commit validado.')
                with (dest/'wal_frames.jsonl').open('w',encoding='utf-8') as index:
                    for i,(base,p,commit) in enumerate(frames,1):
                        check(); kind=('wal_sin_commit' if i>last else 'wal_version_anterior' if latest[p]!=i or p>final_size else 'wal_ultimo_commit_pagina')
                        index.write(json.dumps({'frame':i,'offset':base,'pagina':p,'commit_db_paginas':commit,'estado':kind})+'\n')
                        if result['registros']<max_records:
                            wf.seek(base+24); emit(wf.read(page),p,base+24,kind,i)
        result['limite_alcanzado']=result['registros']>=max_records
        result['notas'].append('Candidatos con estructura de celda íntegra; no acredita eliminación, pertenencia a tabla ni fecha. WAL validado internamente, no demuestra asociación a esta DB. Las etiquetas se refieren al prefijo analizado, no a la vigencia global; versiones anteriores pueden pertenecer a la misma transacción. Se omiten celdas con overflow, índices y registros parciales.')
    E.jsonwrite(dest/'historial_sqlite.json',result); return result
