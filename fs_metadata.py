"""Read-only filesystem geometry and descriptor inspection; no mount or decryption."""
import struct, uuid
import engine as E


def u(b,off,n=4):return int.from_bytes(b[off:off+n],'little')

def inode_sample(f,start,block,table,inode_size,bitmap,count,group,ipg,cancel=None):
    """Bounded metadata sampling only; allocation and contents are not proof of deletion."""
    result=[]
    kinds={0x8000:'regular',0x4000:'directorio',0xa000:'enlace',0x2000:'caracter',0x6000:'bloque',0x1000:'fifo',0xc000:'socket'}
    for idx in range(min(count,64)):
        E.check(cancel)
        f.seek(start+table*block+idx*inode_size); b=f.read(inode_size)
        if len(b)!=inode_size:break
        allocated=bool(bitmap[idx//8]&(1<<(idx%8))); mode=u(b,0,2); kind=mode&0xf000
        if not allocated and not mode and not u(b,20):continue
        flags=u(b,32); record={'inodo':group*ipg+idx+1,'asignado_segun_bitmap':allocated,'modo':oct(mode),'tipo':kinds.get(kind,'desconocido'),'enlaces':u(b,26,2),'tamano_low32':u(b,4),'mtime_unix_low32':u(b,16),'dtime_unix_low32':u(b,20),'flags':hex(flags),'estado':'metadatos_sin_checksum'}
        if kind==0x8000:record['tamano_regular_bytes']=u(b,4)+(u(b,108)<<32)
        if flags&0x80000:
            # Only inspect the inline extent header, not child blocks or file data.
            magic,entries,maxentries,depth=struct.unpack_from('<4H',b,40)
            record['cabecera_extents']={'magic_valida':magic==0xf30a,'entradas':entries,'max_entradas':maxentries,'profundidad':depth,'coherente':magic==0xf30a and 0<=entries<=maxentries<=4 and depth<=5}
        result.append(record)
    return result


def ext_details(f,start,limit,cancel=None):
    if start+2048>limit:return None
    f.seek(start+1024); b=f.read(1024)
    if len(b)!=1024 or b[56:58]!=b'\x53\xef':return None
    log=u(b,24); first=u(b,20); incompat=u(b,96); ro=u(b,100); compat=u(b,92); wide=bool(incompat&0x80)
    block=1024<<log if log<=6 else 0; blocks=u(b,4)+(u(b,0x150)<<32 if wide else 0); free=u(b,12)+(u(b,0x158)<<32 if wide else 0); per=u(b,32); ipg=u(b,40); inode=u(b,88,2) if u(b,76) else 128
    d={'tipo':'EXT','bloques':blocks,'bloque_bytes':block,'bloques_libres_declarados':free,'inodos':u(b,0),'inodos_libres_declarados':u(b,16),'bytes_inodo':inode,'uuid':str(uuid.UUID(bytes=b[104:120])),'etiqueta':b[120:136].split(b'\0')[0].decode('utf-8','replace'),'journal':bool(compat&4),'extents':bool(incompat&0x40),'cifrado_soportado':bool(incompat&0x10000),'feature_incompat':hex(incompat),'feature_ro_compat':hex(ro),'grupos_muestra':[],'advertencias':['No se verifican checksums de metadatos; no demuestra borrado ni disponibilidad de datos.']}
    if not block or not blocks or not per or not ipg or not 128<=inode<=block or inode%4 or first!=(1 if block==1024 else 0) or blocks<=first or blocks*block>limit-start or free>blocks:
        d['estado']='geometria_inconsistente_o_truncada';return d
    groups=(blocks-first+per-1)//per; d['grupos']=groups; d['estado']='geometria_coherente_no_verificada'
    desc=u(b,254,2) if wide else 32
    if incompat&0x10 or ro&0x200 or desc not in (32,64) or (wide and desc!=64):
        d['advertencias'].append('META_BG, BIGALLOC o descriptor no admitido; no se leen grupos.');return d
    off=start+(first+1)*block; n=min(groups,256); d['grupos_muestra_limite']=n
    if off+n*desc>start+blocks*block:return d
    for i in range(n):
        E.check(cancel);f.seek(off+i*desc);g=f.read(desc)
        if len(g)!=desc:break
        def bnum(low,high):return u(g,low)+(u(g,high)<<32 if wide else 0)
        bb,ib,it=(bnum(0,32),bnum(4,36),bnum(8,40)); flags=u(g,18,2)
        itblocks=(ipg*inode+block-1)//block
        valid=all(first<=x<blocks for x in (bb,ib,it)) and it+itblocks<=blocks and len({bb,ib,it})==3
        d['grupos_muestra'].append({'grupo':i,'bitmap_bloques':bb,'bitmap_inodos':ib,'tabla_inodos':it,'bloques_libres_declarados':u(g,12,2)+(u(g,44,2)<<16 if wide else 0),'inodos_libres_declarados':u(g,14,2)+(u(g,46,2)<<16 if wide else 0),'bitmap_inodos_no_inicializado':bool(flags&1),'bitmap_bloques_no_inicializado':bool(flags&2),'rangos_coherentes':valid})
        sample=d['grupos_muestra'][-1]
        # Read allocation maps only when initialized and sizes fit one block.
        # Metadata checksums are not verified; report discrepancies, never repair.
        for label,addr,count,uninit,declared in (
            ('bloques',bb,min(per,blocks-first-i*per),bool(flags&2),sample['bloques_libres_declarados']),
            ('inodos',ib,min(ipg,max(0,d['inodos']-i*ipg)),bool(flags&1),sample['inodos_libres_declarados'])):
            result={'estado':'omitido'}; sample['lectura_bitmap_'+label]=result
            if not valid or uninit or not 0<count<=block*8:continue
            f.seek(start+addr*block); bitmap=f.read(block)
            if len(bitmap)!=block:result['estado']='truncado';continue
            q,r=divmod(count,8); used=sum(v.bit_count() for v in bitmap[:q])+(bitmap[q]&((1<<r)-1)).bit_count() if r else sum(v.bit_count() for v in bitmap[:q])
            result.update(estado='leido_sin_checksum',bits=count,ocupados=used,libres=count-used,coincide_declarado=(count-used==declared))
            if label=='inodos' and i<4:
                sample['muestra_inodos']=inode_sample(f,start,block,it,inode,bitmap,count,i,ipg,cancel)
                sample['muestra_inodos_limite']=min(count,64)
    return d

def f2fs_details(f,start,limit):
    def parse(pos):
        if pos+124>limit:return None
        f.seek(pos);b=f.read(124)
        if len(b)!=124 or u(b,0)!=0xf2f52010:return None
        sec,spb,lb,lseg=(u(b,x) for x in (8,12,16,20));blocks=u(b,36,8);counts=[u(b,x) for x in range(48,72,4)]; addresses=[u(b,x) for x in range(72,96,4)]
        ok=9<=sec<=12 and sec+spb==lb==12 and lseg==9 and blocks>0 and blocks*4096<=limit-start and counts[0]>0 and sum(counts[1:])==counts[0] and addresses[0]==addresses[1] and all(addresses[i]+counts[i]*(1<<lseg)==addresses[i+1] for i in range(1,5)) and addresses[-1]+counts[-1]*(1<<lseg)<=blocks
        return {'version':f'{u(b,4,2)}.{u(b,6,2)}','bloques':blocks,'bloque_bytes':4096 if lb==12 else None,'segmentos':dict(zip(('total','checkpoint','SIT','NAT','SSA','principal'),counts)),'direcciones_bloques':dict(zip(('segmento0','checkpoint','SIT','NAT','SSA','principal'),addresses)),'uuid':str(uuid.UUID(bytes=b[108:124])),'geometria_coherente':ok}
    a=parse(start+1024); b=parse(start+4096+1024)
    if a is None and b is None:return None
    return {'tipo':'F2FS','superbloque_primario':a,'superbloque_secundario':b,'copias_geometria_coincidente':a is not None and a==b,'advertencia':'Geometría preliminar; no se validan CRC ni tablas NAT/SIT, no se recuperan inodos.'}
