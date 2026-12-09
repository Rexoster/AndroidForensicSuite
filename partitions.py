"""Partition table inspection, no writes to images. UEFI GPT CRC32 checks."""
import struct, uuid, zlib

def scan(f,size,sector=512):
    if sector not in (512,4096): raise ValueError('Sector inválido')
    total=size//sector; result={'sector_bytes':sector,'mbr':[],'gpt':[],'advertencias':[]}
    f.seek(0); m=f.read(512)
    if len(m)==512 and m[510:]==b'\x55\xaa':
        for i in range(4):
            e=m[446+i*16:462+i*16]; kind=e[4]; first,n=struct.unpack_from('<II',e,8)
            if not kind or not n: continue
            result['mbr'].append({'indice':i+1,'tipo':hex(kind),'inicio_lba':first,'sectores':n,'offset_bytes':first*sector,'bytes':n*sector,'dentro_imagen':first>0 and first+n<=total,'extendida_o_protectora':kind in (0xee,5,15,133)})
    for lba in sorted({1,total-1}):
        if not 0<lba<total: continue
        f.seek(lba*sector); h=f.read(sector)
        if len(h)<92 or h[:8]!=b'EFI PART': continue
        item={'lba_cabecera':lba,'crc_cabecera_valido':False,'crc_entradas_valido':False,'entradas':[],'valida':False}; result['gpt'].append(item)
        hs,crc=struct.unpack_from('<II',h,12); current,backup,first,last=struct.unpack_from('<QQQQ',h,24); table,n,es,ec=struct.unpack_from('<QIII',h,72)
        if not 92<=hs<=sector: item['error']='Tamaño de cabecera inválido'; continue
        tmp=bytearray(h[:hs]); tmp[16:20]=b'\0'*4; item['crc_cabecera_valido']=zlib.crc32(tmp)==crc
        if not (current==lba and 0<backup<total and backup!=lba and 1<first<=last<total and 0<n<=16384 and 128<=es<=4096 and es%128==0 and table>0 and table*sector+n*es<=size): item['error']='Campos fuera de rango'; continue
        f.seek(table*sector); entries=f.read(n*es); item['crc_entradas_valido']=len(entries)==n*es and zlib.crc32(entries)==ec
        if not item['crc_cabecera_valido'] or not item['crc_entradas_valido']: item['error']='CRC incorrecto; no se usan entradas'; continue
        valid=True
        for i in range(n):
            e=entries[i*es:(i+1)*es]
            if not any(e[:16]): continue
            a,b=struct.unpack_from('<QQ',e,32)
            if not first<=a<=b<=last: valid=False; continue
            item['entradas'].append({'indice':i+1,'nombre':e[56:128].decode('utf-16-le',errors='replace').split('\0')[0],'tipo_guid':str(uuid.UUID(bytes_le=e[:16])),'guid':str(uuid.UUID(bytes_le=e[16:32])),'inicio_lba':a,'fin_lba':b,'offset_bytes':a*sector,'bytes':(b-a+1)*sector})
        ordered=sorted(item['entradas'],key=lambda x:x['inicio_lba'])
        if any(a['fin_lba']>=b['inicio_lba'] for a,b in zip(ordered,ordered[1:])): valid=False
        item['valida']=valid
        if not valid: item['error']='Entradas fuera de rango o solapadas'
    valid=[x for x in result['gpt'] if x['valida']]
    if len(valid)==2 and valid[0]['entradas']!=valid[1]['entradas']: result['advertencias'].append('GPT primaria y secundaria discrepan; revisar manualmente.')
    return result
