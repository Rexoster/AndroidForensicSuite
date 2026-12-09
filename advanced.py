"""Additional offline analysis and optional, separately installed CLI tools."""
import csv, hashlib, json, math, os, shutil, struct, subprocess, sys, time
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone
import engine as E
import partitions
import fs_metadata

TOOLS={'photorec':'https://www.cgsecurity.org/wiki/TestDisk_Download','tsk':'https://www.sleuthkit.org/sleuthkit/download.php','aleapp':'https://github.com/abrignoni/ALEAPP/releases','fqlite':'https://github.com/pawlaszczyk/fqlite/releases','exiftool':'https://exiftool.org/'}

def probe(f, start, size):
    if start<0 or start+2048>size: return None
    f.seek(start+1024); b=f.read(1024)
    if b[56:58]==b'\x53\xef':
        log_block=int.from_bytes(b[24:28],'little'); blocks=int.from_bytes(b[4:8],'little'); inodes=int.from_bytes(b[:4],'little')
        if log_block<=6 and blocks and inodes:
            return {'tipo':'familia EXT2/3/4','offset_bytes':start,'bloque_bytes':1024<<log_block,'bloques_low32':blocks,'inodos':inodes,'validacion':'superbloque preliminar'}
    if b[:4]==b'\x10\x20\xf5\xf2':
        log_block=int.from_bytes(b[16:20],'little')
        if log_block==12: return {'tipo':'F2FS','offset_bytes':start,'bloque_bytes':4096,'validacion':'superbloque preliminar'}
    return None

def partition_candidates(f,size,sector):
    offsets={0}; f.seek(0); mbr=f.read(512)
    if len(mbr)==512 and mbr[510:]==b'\x55\xaa':
        for i in range(4):
            e=mbr[446+i*16:462+i*16]; start,n=struct.unpack_from('<II',e,8)
            if e[4] not in (0,0xee,0x05,0x0f,0x85) and start and n and (start+n)*sector<=size: offsets.add(start*sector)
    f.seek(sector); g=f.read(sector)
    if len(g)>=92 and g[:8]==b'EFI PART':
        lba,n,entrysize=struct.unpack_from('<QII',g,72)
        if 128<=entrysize<=4096 and 0<n<=16384 and lba*sector+n*entrysize<=size:
            f.seek(lba*sector)
            for _ in range(n):
                e=f.read(entrysize); first,last=struct.unpack_from('<QQ',e,32)
                if any(e[:16]) and 0<first<=last and (last+1)*sector<=size: offsets.add(first*sector)
    return sorted(offsets)

def inspect_image(source,output,log=print,cancel=None,sector=512):
    source=Path(source).resolve(); E.separate(source,output)
    if not source.is_file() or sector not in (512,4096): raise ValueError('Imagen o sector inválido.')
    case=E.new_case(output,'diagnostico_imagen',source)
    try:
        initial=E.sha256(source,cancel); size=source.stat().st_size; found=[]
        with source.open('rb') as f:
            table=partitions.scan(f,size,sector)
            E.jsonwrite(case/'particiones.json',table)
            offsets={0}; limits={0:size}
            for item in table['mbr']:
                if item['dentro_imagen'] and not item['extendida_o_protectora']:
                    offsets.add(item['offset_bytes']); limits[item['offset_bytes']]=item['offset_bytes']+item['bytes']
            for g in table['gpt']:
                if g['valida']:
                    for entry in g['entradas']:
                        offsets.add(entry['offset_bytes']); limits[entry['offset_bytes']]=entry['offset_bytes']+entry['bytes']
            for offset in sorted(offsets):
                E.check(cancel); item=probe(f,offset,size)
                detail=fs_metadata.ext_details(f,offset,limits[offset],cancel) or fs_metadata.f2fs_details(f,offset,limits[offset])
                if item or detail:
                    item=item or {'tipo':detail['tipo'],'offset_bytes':offset}; item['detalle_geometria']=detail; found.append(item)
            f.seek(0)
            with (case/'entropia.csv').open('w',newline='',encoding='utf-8-sig') as out:
                w=csv.writer(out); w.writerow(['offset','bytes','entropia_bits_por_byte','porcentaje_ceros']); pos=0
                # Use a 64 KiB sample from each 4 MiB window, not a full entropy scan.
                while pos<size:
                    E.check(cancel); f.seek(pos); b=f.read(65536); c=Counter(b); n=len(b)
                    entropy=-sum((v/n)*math.log2(v/n) for v in c.values()) if n else 0
                    w.writerow([pos,n,round(entropy,5),round(c[0]*100/n,3) if n else 0]); pos+=4*E.MIB
        final=E.sha256(source,cancel)
        E.jsonwrite(case/'sistemas.json',{'sector_bytes':sector,'detecciones':found,'notas':'MBR primario y GPT con CRC de cabecera/entradas; no interpreta inodos F2FS ni demuestra cifrado.'})
        E.end_case(case,'completo' if initial==final else 'origen_modificado',sha256_inicial=initial,sha256_final=final,origen_sin_cambios=initial==final); log(f'Diagnóstico: {len(found)} sistemas candidatos'); return case
    except E.Cancelled: E.end_case(case,'cancelado'); return case
    except Exception as exc: E.end_case(case,'error',error=str(exc)); raise

def category(path):
    s=path.suffix.lower(); parts={p.lower() for p in path.parts}; flags=[]
    if parts&{'cache','.cache','thumbnails','.thumbnails','thumbs'}: flags.append('ruta_cache_o_miniatura')
    for k,exts in {'imagen':'.jpg .jpeg .png .gif .webp .heic .bmp .tif .tiff','video':'.mp4 .mov .avi .mkv .webm .3gp .m4v','audio':'.wav .mp3 .ogg .m4a .aac .opus','documento':'.pdf .docx .xlsx .txt .csv','base_datos':'.db .sqlite .sqlite3 .db-wal .db-journal'}.items():
        if s in exts.split(): return k,flags
    return 'otro',flags

def catalog(source,output,log=print,cancel=None):
    source=Path(source).resolve(); E.separate(source,output)
    if not source.is_dir(): raise ValueError('Selecciona carpeta de evidencia o resultados.')
    case=E.new_case(output,'catalogo',source); count=0; errors=0
    try:
        import sqlite3
        db=sqlite3.connect(case/'catalogo.sqlite')
        try:
            db.execute('create table archivos(ruta text, bytes integer, mtime_utc text, sha256 text, categoria text, indicadores text)'); db.execute('create index idx_hash on archivos(sha256)')
            def walk_error(exc):
                nonlocal errors
                errors+=1; log(str(exc))
            for root,dirs,files in os.walk(source,followlinks=False,onerror=walk_error):
                dirs[:]=[x for x in dirs if not (Path(root)/x).is_symlink() and not getattr(Path(root)/x,'is_junction',lambda:False)()]
                for name in files:
                    E.check(cancel); p=Path(root)/name
                    if p.is_symlink() or not p.is_file(): continue
                    try:
                        st=p.stat(); h=E.sha256(p,cancel); rel=p.relative_to(source); kind,flags=category(rel)
                        if p.stat().st_mtime_ns!=st.st_mtime_ns or p.stat().st_size!=st.st_size: flags.append('origen_posiblemente_modificado')
                        db.execute('insert into archivos values(?,?,?,?,?,?)',(str(rel),st.st_size,datetime.fromtimestamp(st.st_mtime,timezone.utc).isoformat(),h,kind,','.join(flags))); count+=1
                    except OSError as exc: errors+=1; log(str(exc))
            db.commit()
            for file,query,header in [('cronologia.csv','select mtime_utc,ruta,categoria,sha256,indicadores from archivos order by mtime_utc,ruta',['mtime_utc','ruta','categoria','sha256','indicadores']),('duplicados.csv','select a.sha256,a.ruta,a.bytes from archivos a join (select sha256 from archivos group by sha256 having count(*)>1) b on a.sha256=b.sha256 order by a.sha256,a.ruta',['sha256','ruta','bytes'])]:
                with (case/file).open('w',newline='',encoding='utf-8-sig') as out:
                    w=csv.writer(out); w.writerow(header)
                    for row in db.execute(query): E.check(cancel); w.writerow([E.csv_text(x) for x in row])
            summary=dict(db.execute('select categoria,count(*) from archivos group by categoria').fetchall()); E.jsonwrite(case/'resumen.json',{'categorias':summary,'nota':'Fecha mtime de la copia; no equivale a fecha de actividad o eliminación.'})
        finally: db.close()
        E.end_case(case,'completo_con_errores' if errors else 'completo',archivos=count,errores=errors); return case
    except E.Cancelled: E.end_case(case,'cancelado',archivos=count); return case
    except Exception as exc: E.end_case(case,'error',error=str(exc)); raise

def resolve_program(path):
    p=Path(path).expanduser()
    found=str(p.resolve()) if p.is_file() else shutil.which(path)
    if not found: raise FileNotFoundError(f'No se encontró: {path}. Instala desde la fuente oficial.')
    if Path(found).suffix.lower() in ('.bat','.cmd'): raise ValueError('Selecciona un ejecutable o script Python, no BAT/CMD.')
    return found

def build_commands(tool,program,source,case,offset=0,sector=512):
    program=str(program); source=str(source); case=Path(case)
    if tool=='photorec': return [('photorec',[program,'/log','/d',str(case/'recuperados'),'/cmd',source,'partition_none,options,mode_ext2,fileopt,everything,enable,search'])]
    if tool=='tsk':
        # Program is a directory containing the suite, or path to mmls.
        folder=Path(program) if Path(program).is_dir() else Path(program).parent
        def exe(name): return resolve_program(str(folder/(name+('.exe' if os.name=='nt' else ''))))
        args=['-i','raw','-b',str(sector),'-o',str(offset),source]
        return [('particiones',[exe('mmls'),'-i','raw','-b',str(sector),source]),('sistema',[exe('fsstat'),*args]),('eliminados',[exe('fls'),'-r','-d','-p',*args]),('bodyfile',[exe('fls'),'-r','-m','/',*args])]
    if tool=='aleapp':
        cmd=[resolve_program('python') if getattr(sys,'frozen',False) else sys.executable,program] if Path(program).suffix.lower()=='.py' else [program]
        mode='fs' if Path(source).is_dir() else {'.zip':'zip','.tar':'tar','.gz':'gz'}.get(Path(source).suffix.lower(),'raw')
        return [('aleapp',cmd+['-t',mode,'-i',source,'-o',str(case/'reporte')])]
    if tool=='fqlite':
        import setup_core
        java=setup_core.load_config().get('java','java')
        return [('fqlite',[resolve_program(java),'-jar',program,'--json',str(case/'registros.json'),'--summary',source])]
    if tool=='exiftool': return [('exiftool',[program,'-r','-json','-G1','-a',source])]
    raise ValueError('Motor desconocido')

def run_external(tool,program,source,output,log=print,cancel=None,offset=0,sector=512):
    source=Path(source).resolve(); E.separate(source,output)
    if tool not in TOOLS or not source.exists() or offset<0 or sector not in (512,4096): raise ValueError('Parámetros inválidos')
    if tool in ('tsk','photorec','fqlite') and not source.is_file(): raise ValueError('El motor necesita un archivo, no un dispositivo o carpeta.')
    if tool=='fqlite':
        with source.open('rb') as f:
            if f.read(16)!=b'SQLite format 3\x00': raise ValueError('Selecciona una base SQLite legible.')
        if Path(program).suffix.lower()!='.jar': raise ValueError('Selecciona el JAR headless de FQLite.')
    if tool=='tsk' and Path(program).is_dir(): program=str(Path(program).resolve())
    else: program=resolve_program(program)
    case=E.new_case(output,'externo_'+tool,source); results=[]; before={}
    try:
        # Hash input files and sidecars; directory tools require an already preserved copy.
        sources=[source] if source.is_file() else []
        if tool=='fqlite':
            sources.extend(p for s in ('-wal','-journal','-shm') if (p:=Path(str(source)+s)).is_file() and not p.is_symlink())
        before={str(p):E.sha256(p,cancel) for p in sources}
        working=source
        if tool=='fqlite':
            staging=case/'copia_trabajo'; staging.mkdir()
            for p in sources:
                E.check(cancel); dest=staging/p.name
                with p.open('rb') as src: E.copy_range(src,0,p.stat().st_size,dest,cancel)
            working=staging/source.name
        if tool=='photorec': (case/'recuperados').mkdir()
        if tool=='aleapp': (case/'reporte').mkdir()
        for label,cmd in build_commands(tool,program,working,case,offset,sector):
            E.check(cancel); log('Ejecutando '+label); result={'motor':label,'argv':cmd,'inicio':E.utc()}; results.append(result); E.jsonwrite(case/'ejecuciones.json',results)
            with (case/(label+'.txt')).open('wb') as stdout,(case/(label+'.stderr.txt')).open('wb') as stderr:
                proc=subprocess.Popen(cmd,cwd=case,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,shell=False)
                try:
                    while proc.poll() is None: E.check(cancel); time.sleep(.15)
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        try: proc.wait(timeout=5)
                        except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                result.update(codigo=proc.returncode,fin=E.utc()); E.jsonwrite(case/'ejecuciones.json',results)
        after={str(p):E.sha256(p,cancel) for p in sources}; same=before==after if sources else None
        failed=any(r['codigo']!=0 for r in results)
        E.end_case(case,'origen_modificado' if same is False else ('completo_con_errores' if failed else 'completo'),sha256_inicial=before,sha256_final=after,origen_sin_cambios=same,nota='La salida del motor externo requiere revisión; carpetas no verificadas globalmente.')
        return case
    except E.Cancelled: E.end_case(case,'cancelado',sha256_inicial=before); return case
    except Exception as exc: E.end_case(case,'error',error=str(exc)); raise
