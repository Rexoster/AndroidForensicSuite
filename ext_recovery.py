"""Bounded, read-only extraction from a known regular-file EXT4 inode in a local image.
Based on the public Linux EXT4 format. No journal replay or decryption.
"""
import hashlib
from bisect import bisect_right
import struct
from pathlib import Path
import engine as E
import evidence
from fs_metadata import u

MAX_BYTES=1024**3
MAX_NODES=16384
MAX_EXTENTS=65536

def _crc_table():
    result=[]
    for i in range(256):
        for _ in range(8): i=(i>>1) ^ (0x82f63b78 if i&1 else 0)
        result.append(i)
    return tuple(result)

_CRC32C_TABLE=_crc_table()

def crc32c_raw(data, seed=0xffffffff):
    """Linux-style CRC32C (no final XOR)."""
    for b in data: seed=(seed>>8)^_CRC32C_TABLE[(seed^b)&255]
    return seed


class ExtVolume:
    def __init__(self, f, start, image_size, cancel=None):
        self.f=f; self.start=start; self.cancel=cancel; self.groups={}; self.maps={}
        if not isinstance(start,int) or start<0 or start+2048>image_size: raise ValueError('Offset de partición inválido.')
        f.seek(start+1024); s=f.read(1024)
        if len(s)!=1024 or u(s,56,2)!=0xef53: raise ValueError('No se encontró superbloque EXT válido en ese offset.')
        log=u(s,24); self.block=1024<<log if log<=6 else 0
        self.first=u(s,20); self.per=u(s,32); self.ipg=u(s,40); self.count=u(s,0)
        inc=u(s,96); ro=u(s,100); self.wide=bool(inc&0x80); self.blocks=u(s,4)+(u(s,0x150)<<32 if self.wide else 0)
        self.metadata_csum=bool(ro&0x400)
        self.csum_seed=u(s,0x270) if inc&0x2000 else crc32c_raw(s[104:120])
        if self.metadata_csum:
            if s[0x175]!=1 or crc32c_raw(s[:1020])!=u(s,1020):
                raise ValueError('Checksum CRC32C del superbloque EXT4 inválido o algoritmo no admitido.')
        self.inode_size=u(s,88,2) if u(s,76) else 128; self.desc=u(s,254,2) if self.wide else 32
        # Reject unsupported layouts and filesystems requiring journal replay.
        if not inc&0x40 or inc&~(0x2|0x40|0x80|0x100|0x200|0x400|0x2000|0x4000|0x8000|0x10000|0x20000) or inc&0x4 or ro&0x200 or self.desc!=(64 if self.wide else 32): raise ValueError('Configuración EXT no admitida (p. ej. META_BG, BIGALLOC, journal pendiente o característica desconocida).')
        if not self.block or not self.blocks>self.first or self.first!=(1 if self.block==1024 else 0) or self.blocks*self.block>image_size-start or not 0<self.per<=self.block*8 or not 0<self.ipg<=self.block*8 or not 128<=self.inode_size<=self.block or self.block%self.inode_size or self.inode_size&(self.inode_size-1): raise ValueError('Geometría EXT inválida.')
        self.ng=(self.blocks-self.first+self.per-1)//self.per
        self.gdt=(self.first+1)*self.block
        if not 0<self.count<=self.ng*self.ipg or self.gdt+self.ng*self.desc>self.blocks*self.block: raise ValueError('Tabla de grupos fuera de límites.')
    def read(self, pos, length):
        E.check(self.cancel)
        if pos<0 or length<0 or pos+length>self.blocks*self.block: raise ValueError('Lectura fuera de volumen.')
        self.f.seek(self.start+pos); data=self.f.read(length)
        if len(data)!=length: raise ValueError('Imagen truncada.')
        return data
    def group(self, n):
        if not 0<=n<self.ng: raise ValueError('Grupo fuera de rango.')
        if n not in self.groups:
            b=self.read(self.gdt+n*self.desc,self.desc)
            if self.metadata_csum:
                expected=u(b,30,2)
                payload=b[:30]+b'\0\0'+b[32:]
                actual=crc32c_raw(payload,crc32c_raw(n.to_bytes(4,'little'),self.csum_seed))&0xffff
                if actual!=expected: raise ValueError('Checksum CRC32C del descriptor de grupo EXT4 inválido.')
            bb,ib,it=(u(b,i)+(u(b,i+32)<<32 if self.wide else 0) for i in (0,4,8)); flags=u(b,18,2)
            tables=(self.ipg*self.inode_size+self.block-1)//self.block
            if not all(self.first<=x<self.blocks for x in (bb,ib,it)) or len({bb,ib,it})!=3 or it+tables>self.blocks or any(it<=x<it+tables for x in (bb,ib)):
                raise ValueError('Descriptor de grupo inconsistente.')
            self.groups[n]=(bb,ib,it,flags)
        return self.groups[n]
    def bitmap(self,n,inode=False):
        key=n,inode
        if key not in self.maps:
            bb,ib,it,flags=self.group(n)
            if flags&(1 if inode else 2): raise ValueError('Bitmap no inicializado; no se puede confirmar asignación.')
            if len(self.maps)>=256: self.maps.clear()
            data=self.read((ib if inode else bb)*self.block,self.block)
            if self.metadata_csum:
                desc=self.read(self.gdt+n*self.desc,self.desc)
                off=26 if inode else 24
                expected=u(desc,off,2)+(u(desc,off+32,2)<<16 if self.wide else 0)
                length=(self.ipg if inode else self.per)//8
                if length<=0 or length>self.block: raise ValueError('Longitud de bitmap inválida.')
                actual=crc32c_raw(data[:length],self.csum_seed)
                if not self.wide: actual &= 0xffff
                if actual!=expected: raise ValueError('Checksum CRC32C del bitmap EXT4 inválido.')
            self.maps[key]=data
        return self.maps[key]
    def block_allocated(self,b):
        group,i=divmod(b-self.first,self.per)
        return bool(self.bitmap(group)[i//8]&(1<<(i%8)))
    def inode(self,num):
        if not 1<=num<=self.count: raise ValueError('Número de inodo fuera de rango.')
        group,i=divmod(num-1,self.ipg); _,_,it,_=self.group(group)
        bitmap=self.bitmap(group,True); allocated=bool(bitmap[i//8]&(1<<(i%8)))
        b=self.read(it*self.block+i*self.inode_size,self.inode_size)
        if self.metadata_csum:
            data=bytearray(b); expected=u(b,124,2); data[124:126]=b'\0\0'
            high=len(b)>131 and u(b,128,2)>=4
            if high: expected|=u(b,130,2)<<16; data[130:132]=b'\0\0'
            seed=crc32c_raw(num.to_bytes(4,'little'),self.csum_seed)
            seed=crc32c_raw(b[100:104],seed)
            actual=crc32c_raw(data,seed)
            if not high: actual &= 0xffff
            if actual!=expected: raise ValueError('Checksum CRC32C del inodo EXT4 inválido.')
        mode=u(b,0,2); flags=u(b,32); size=u(b,4)+(u(b,108)<<32)
        # regular extent-based file only; encrypted, inline, compressed, verity and EA inodes excluded
        if mode&0xf000!=0x8000 or not flags&0x80000 or flags&(0x4|0x800|0x100000|0x200000|0x10000000): raise ValueError('Inodo no regular, sin extents o con datos cifrados/comprimidos/inline/verity/EA.')
        if not 0<size<=MAX_BYTES: raise ValueError('Tamaño no admitido; máximo 1 GiB por archivo.')
        if not allocated and not u(b,20): raise ValueError('Inodo libre sin fecha de eliminación residual; no se exporta.')
        return b,allocated,size
    def plan(self,num):
        b,allocated,size=self.inode(num); out=[]; seen=set(); depth=u(b,46,2)
        if depth>5: raise ValueError('Profundidad de árbol inválida.')
        def walk(data,expected,lo,hi,root=False):
            E.check(self.cancel)
            if len(data)<12: raise ValueError('Nodo truncado.')
            magic,n,maxn,d=struct.unpack_from('<4H',data)
            capacity=(len(data)-12)//12
            if magic!=0xf30a or d!=expected or not 0<maxn<=capacity or not 0<=n<=maxn: raise ValueError('Cabecera de extents inválida.')
            # An allocated regular sparse file may have a valid empty extent root.
            # Do not interpret an empty tree in an unallocated inode as recoverable data.
            if n==0:
                if root and d==0 and allocated: return
                raise ValueError('Árbol de extents vacío sin asignación válida.')
            keys=[u(data,12+12*i) for i in range(n)]
            if keys!=sorted(set(keys)) or keys[0]<lo or keys[-1]>=hi: raise ValueError('Claves de extents inválidas.')
            for i,key in enumerate(keys):
                E.check(self.cancel); entry=data[12+i*12:24+i*12]; end=keys[i+1] if i+1<n else hi
                if d:
                    child=u(entry,4)+(u(entry,8,2)<<32)
                    if not self.first<=child<self.blocks or child in seen or len(seen)>=MAX_NODES: raise ValueError('Nodo externo fuera de rango, repetido o exceso de nodos.')
                    seen.add(child); child_data=self.read(child*self.block,self.block)
                    if self.metadata_csum:
                        tail=12+12*u(child_data,4,2)
                        if tail+4>len(child_data): raise ValueError('Checksum de nodo extent fuera de límites.')
                        seed=crc32c_raw(num.to_bytes(4,'little'),self.csum_seed)
                        seed=crc32c_raw(b[100:104],seed)
                        if crc32c_raw(child_data[:tail],seed)!=u(child_data,tail): raise ValueError('Checksum CRC32C del nodo extent inválido.')
                    walk(child_data,d-1,key,end)
                else:
                    length=u(entry,4,2); unwritten=length>32768; count=length-32768 if unwritten else length; physical=u(entry,8)+(u(entry,6,2)<<32)
                    if not count or key+count>end or not self.first<=physical<self.blocks or physical+count>self.blocks or len(out)>=MAX_EXTENTS: raise ValueError('Extent fuera de rango, solapado o exceso de entradas.')
                    out.append({'logico':key,'fisico':physical,'bloques':count,'sin_escribir':unwritten})
        walk(b[40:100],depth,0,2**32,True)
        # reject physical overlap, including overlap with extent tree nodes
        intervals=sorted((x['fisico'],x['fisico']+x['bloques']) for x in out)
        if any(a[1]>c[0] for a,c in zip(intervals,intervals[1:])): raise ValueError('Extents físicos solapados.')
        starts=[a for a,_ in intervals]
        for node in seen:
            i=bisect_right(starts,node)-1
            if i>=0 and node<intervals[i][1]: raise ValueError('Nodo de árbol solapado con datos.')
            if self.block_allocated(node)!=allocated: raise ValueError('Asignación de nodo externo no coincide con inodo.')
        # For unallocated inode, refuse any reused block; for active file, require allocated blocks.
        used_blocks=(size+self.block-1)//self.block
        for x in out:
            count=min(x['bloques'],max(0,used_blocks-x['logico']))
            for p in range(x['fisico'],x['fisico']+count):
                if p%1024==0:E.check(self.cancel)
                if self.block_allocated(p)!=allocated: raise ValueError('Asignación de bloques no coincide con el inodo; posible reutilización o metadatos inconsistentes.')
        return {'inodo':num,'asignado_segun_bitmap':allocated,'dtime_unix_low32':u(b,20),'tamano_bytes':size,'bloque_bytes':self.block,'offset_particion_bytes':self.start,'extents':out,'nodos_externos':len(seen),'estado_metadatos':'crc32c_verificado_en_estructuras_leidas' if self.metadata_csum else 'coherencia_estructural_sin_checksum'}
    def export(self,plan,target):
        remaining=plan['tamano_bytes']; cursor=0; h=hashlib.sha256(); zero=bytes(1024*1024)
        with open(target,'xb') as dst:
            def zeros(n):
                nonlocal cursor
                while n:
                    E.check(self.cancel); q=min(n,len(zero)); data=zero[:q]; dst.write(data); h.update(data); n-=q; cursor+=q
            for x in plan['extents']:
                pos=x['logico']*self.block
                if pos>=remaining: break
                zeros(pos-cursor); length=min(x['bloques']*self.block,remaining-cursor)
                if x['sin_escribir']: zeros(length); continue
                base=x['fisico']*self.block
                while length:
                    n=min(length,1024*1024); data=self.read(base,n); dst.write(data); h.update(data); cursor+=n; base+=n; length-=n
            zeros(remaining-cursor)
        return h.hexdigest()


def recover(source,output,inode,offset=0,log=print,cancel=None):
    src=Path(source).absolute(); p=evidence.local_file(src.parent,src.name); E.separate(p,output); E.check(cancel)
    case=E.new_case(output,'ext4_inodo',p); temp=case/'provisional.bin'; report={'estado':'en_proceso','advertencia':'Exportación por extents de imagen local; checksums CRC32C cuando metadata_csum está habilitado y el formato es compatible. Un inodo libre y bloques libres no prueban que los bytes pertenezcan al archivo original. Los huecos lógicos se representan con ceros según EXT4.'}
    try:
        initial=E.sha256(p,cancel); report['sha256_origen_inicial']=initial
        with p.open('rb') as f:
            volume=ExtVolume(f,offset,p.stat().st_size,cancel); report.update(volume.plan(inode)); digest=volume.export(report,temp)
        final=E.sha256(p,cancel); report['sha256_origen_final']=final
        if final!=initial or E.sha256(temp,cancel)!=digest: raise ValueError('Integridad del origen o derivado cambió.')
        name=f'inodo_{inode}.bin'; temp.rename(case/name); report.update(estado='derivado_actual' if report['asignado_segun_bitmap'] else 'candidato_residual_no_confirmado',archivo=name,sha256=digest); E.end_case(case,'completo'); log('Exportación terminada: '+report['estado'])
    except E.Cancelled: report['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as exc: report.update(estado='error',error=str(exc)); E.end_case(case,'error',error=str(exc)); log(str(exc))
    finally: temp.unlink(missing_ok=True); E.jsonwrite(case/'ext4_inodo.json',report)
    return case
