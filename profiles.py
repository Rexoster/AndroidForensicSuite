"""Task-oriented local/authorized logical acquisition profiles; preserve originals."""
from pathlib import Path
import csv, hashlib, json, os, stat, shutil
import engine as E
import automatic, advanced, ewf, sqlite_lab, sparse
from images import SplitImage

PROFILES = {
    'acquire': ('01  Solo adquisición / Autopsy', 'Copia íntegra del origen accesible, manifiesto SHA-256 e instrucciones de importación; sin recuperar ni interpretar.', None),
    'photos': ('02  Fotografías', 'Fotografías, imágenes y miniaturas; candidatos por firmas en imágenes binarias.', frozenset(('jpg','png','gif','webp'))),
    'videos': ('03  Videos', 'Videos y contenedores multimedia; no garantiza reproducción ni eliminación previa.', frozenset(('mp4','avi','mkv','webm'))),
    'media': ('04  Multimedia', 'Fotografías, videos y audio en una sola operación.', frozenset(('jpg','png','gif','webp','mp4','avi','mkv','webm','wav'))),
    'audio': ('05  Audio', 'Audio existente; en imágenes binarias, recuperación de WAV.', frozenset(('wav',))),
    'documents': ('06  Documentos', 'Documentos existentes; búsqueda de PDF y contenedores ZIP en imágenes.', frozenset(('pdf','zip'))),
    'sqlite': ('07  Bases de datos SQLite', 'Bases accesibles o candidatos SQLite; laboratorio, WAL y Journal si están presentes.', frozenset(('sqlite',))),
    'all': ('08  Análisis general', 'Todos los formatos del motor de firmas o inventario, SQLite y catálogo de archivos accesibles.', None),
}
CATEGORIES={'photos':{'imagen'},'videos':{'video'},'media':{'imagen','video','audio'},'audio':{'audio'},'documents':{'documento'},'sqlite':{'base_datos'}}

def plain(p):
    s=p.lstat(); return not p.is_symlink() and not getattr(s,'st_file_attributes',0)&0x400 and stat.S_ISREG(s.st_mode)

def walk(root, errors, cancel):
    def onerror(e): errors.append(str(e))
    for folder,dirs,files in os.walk(root,followlinks=False,onerror=onerror):
        E.check(cancel); p=Path(folder)
        for d in list(dirs):
            try:
                q=p/d; s=q.lstat()
                if q.is_symlink() or getattr(s,'st_file_attributes',0)&0x400 or not stat.S_ISDIR(s.st_mode):
                    dirs.remove(d); errors.append('Directorio no regular omitido: '+str(q.relative_to(root)))
            except OSError as e: dirs.remove(d); errors.append(str(e))
        dirs.sort()
        for name in sorted(files):
            E.check(cancel); q=p/name
            try:
                if plain(q): yield q
                else: errors.append('Archivo no regular omitido: '+str(q.relative_to(root)))
            except OSError as e: errors.append(str(e))

def copy_checked(src,dst,cancel=None):
    if not plain(src): raise ValueError('Origen no regular.')
    st=src.stat(); dst.parent.mkdir(parents=True,exist_ok=True)
    if st.st_size>shutil.disk_usage(dst.parent).free: raise OSError('Espacio insuficiente para la copia.')
    h=hashlib.sha256(); created=False
    try:
        with src.open('rb') as f, dst.open('xb') as g:
            created=True
            while (b:=f.read(4*E.MIB)):
                E.check(cancel); h.update(b); g.write(b)
        digest=h.hexdigest(); after=src.stat()
        if (st.st_size,st.st_mtime_ns,st.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino) or E.sha256(src,cancel)!=digest or E.sha256(dst,cancel)!=digest:
            raise IOError('La copia o el origen cambió durante la verificación.')
        os.utime(dst,ns=(st.st_atime_ns,st.st_mtime_ns))
        return {'bytes':st.st_size,'sha256':digest,'mtime_ns_origen':st.st_mtime_ns}
    except BaseException:
        if created: dst.unlink(missing_ok=True)
        raise

def category(p):
    # Identify common content signatures even if a file lacks an extension.
    with p.open('rb') as f: b=f.read(16)
    if b.startswith(b'SQLite format 3\0'): return 'base_datos','cabecera_sqlite'
    if b.startswith((b'\xff\xd8\xff',b'\x89PNG\r\n\x1a\n',b'GIF87a',b'GIF89a')): return 'imagen','firma'
    if b[:4]==b'RIFF' and b[8:12] in (b'WEBP',b'AVI ',b'WAVE'): return {b'WEBP':'imagen',b'AVI ':'video',b'WAVE':'audio'}[b[8:12]],'firma'
    if b.startswith(b'%PDF-'): return 'documento','firma'
    if b[4:8]==b'ftyp' and b[8:12] not in (b'heic',b'heix',b'avif',b'mif1',b'hevc',b'msf1',b'avis'):
        return ('audio' if p.suffix.lower() in ('.m4a','.m4b') or b[8:12] in (b'M4A ',b'M4B ') else 'video'),'contenedor_no_decodificado'
    return advanced.category(p)[0],'extension_no_validada'

def run(profile, kind, source, output, *, authorized=False, adb='adb', device=None, config=None, cap=64, hits=10000, log=print, cancel=None, review=False):
    if not authorized: raise PermissionError('Se requiere autorización expresa.')
    if profile not in PROFILES or kind not in ('usb','folder','raw','split','ewf','sparse'): raise ValueError('Perfil u origen no admitido.')
    if not 1<=cap<=1024 or hits<1: raise ValueError('Límites inválidos.')
    if kind=='usb':
        if not device or device.get('state')!='device': raise ValueError('Selecciona un dispositivo autorizado.')
        exe=automatic.resolve_adb(adb); current=automatic.select_ready(automatic.discover(exe),device['serial'])
        if device.get('transport_id') and current.get('transport_id')!=device['transport_id']: raise ValueError('Cambió la conexión; vuelve a seleccionar el teléfono.')
        source_desc=device['serial']
    elif kind=='split':
        image=SplitImage(source); source_desc=str(image)
        for p in image.parts: E.separate(p,output)
    else:
        original=Path(source).absolute()
        if original.is_symlink() or getattr(original.lstat(),'st_file_attributes',0)&0x400: raise ValueError('Origen no regular.')
        source=original.resolve(strict=True); E.separate(source,output); source_desc=str(source)
        if kind=='folder' and not source.is_dir(): raise ValueError('Selecciona una carpeta.')
        if kind!='folder' and not plain(source): raise ValueError('Selecciona un archivo regular.')
        if kind=='ewf' and source.suffix.lower()!='.e01': raise ValueError('Selecciona el primer segmento E01.')
    E.check(cancel); case=E.new_case(output,'perfil_'+profile,source_desc); steps=[]; errors=[]; rows=[]; status='completo'; stage=''
    report={'perfil':profile,'nombre':PROFILES[profile][0],'origen_tipo':kind,'etapas':steps,'errores':errors,'archivos':rows,'notas':['Solo información propia o autorizada. Las firmas y extensiones no prueban eliminación ni integridad audiovisual.','El USB obtiene exclusivamente almacenamiento compartido accesible; no es adquisición física.','Los hashes USB corresponden a la copia local, no al teléfono.']}
    def save(): E.jsonwrite(case/'perfil.json',report)
    def step(name,fn):
        nonlocal status
        E.check(cancel); log(name); item={'nombre':name,'estado':'en_proceso'}; steps.append(item); save()
        try:
            result=fn(); d=json.loads((result/'caso.json').read_text(encoding='utf-8')); item.update(estado=d['estado'],subcaso=str(result.relative_to(case))); save()
            if d['estado']=='cancelado': raise E.Cancelled()
            if d['estado'] in ('error','origen_modificado'): raise IOError(name+': '+d['estado'])
            if d['estado']!='completo': status='parcial'
            return result
        except E.Cancelled: item['estado']='cancelado'; raise
        except Exception as exc: item.update(estado='error',detalle=str(exc)); raise
    def add(src,dst,rel,classification,method):
        info=copy_checked(src,dst,cancel); rows.append({'ruta_origen':str(rel),'archivo':str(dst.relative_to(case)),'categoria':classification,'procedencia':method,**info})
    def local_folder(root, already_copied=False):
        nonlocal status
        if profile=='acquire' and not already_copied: (case/'evidencia').mkdir(exist_ok=True)
        if profile=='all':
            step('Inventario y SQLite',lambda:E.inventory(root,case,True,log,cancel)); step('Catálogo y cronología',lambda:advanced.catalog(root,case,log,cancel))
            if not review:return
        for p in walk(root,errors,cancel):
            rel=p.relative_to(root)
            try:
                if profile=='acquire':
                    if already_copied: rows.append({'ruta_origen':str(rel),'archivo':str(p.relative_to(case)),'categoria':'sin_analizar','procedencia':'copia_logica_adb','bytes':p.stat().st_size,'sha256':E.sha256(p,cancel)})
                    else: add(p,case/'evidencia'/rel,rel,'sin_analizar','copia_local')
                    continue
                cat,method=category(p)
                if profile!='all' and cat not in CATEGORIES[profile]: continue
                if profile=='sqlite':
                    if method!='cabecera_sqlite': continue
                    sub=step('Laboratorio SQLite: '+str(rel),lambda:sqlite_lab.run(p,case,config,log,cancel))
                    rows.append({'ruta_origen':str(rel),'archivo':str(sub.relative_to(case)),'categoria':cat,'procedencia':'base_existente','sha256':E.sha256(p,cancel),'bytes':p.stat().st_size})
                elif already_copied and review: rows.append({'ruta_origen':str(rel),'archivo':str(p.relative_to(case)),'categoria':cat,'procedencia':'archivo_existente_'+method,'bytes':p.stat().st_size,'sha256':E.sha256(p,cancel)})
                else: add(p,case/'seleccion'/cat/rel,rel,cat,'archivo_existente_'+method)
            except (OSError,ValueError) as e: errors.append(str(rel)+': '+str(e)); status='parcial'
    try:
        save()
        if kind=='usb':
            folder=case/'evidencia'; folder.mkdir(); log('Adquisición lógica autorizada del almacenamiento compartido.'); item={'nombre':'Adquisición ADB','estado':'en_proceso'}; steps.append(item); save()
            rc=automatic.run_pull(exe,current,folder,case/'adb.log',cancel); item.update(estado='completo' if rc==0 else 'parcial',codigo_adb=rc)
            if rc: status='parcial'; errors.append('ADB devolvió '+str(rc)+'; solo se conserva la copia disponible.')
            if profile not in ('acquire','all'): step('Inventario de la copia lógica completa',lambda:E.inventory(folder,case,False,log,cancel))
            local_folder(folder,True)
        elif kind=='folder': local_folder(source)
        elif profile=='acquire':
            if kind=='split':
                # Preserve explicit order and bytes in a standard single RAW derivative.
                dst=case/'evidencia'/'imagen.raw'; dst.parent.mkdir(); temp=dst.with_suffix('.raw.part'); before,parts=image.hash_manifest(E.check,cancel)
                if image.stat().st_size>shutil.disk_usage(dst.parent).free: raise OSError('Espacio insuficiente.')
                try:
                    with image.open('rb') as f,temp.open('xb') as g:
                        while (b:=f.read(4*E.MIB)): E.check(cancel); g.write(b)
                    after,parts2=image.hash_manifest(E.check,cancel)
                    if before!=after or parts!=parts2 or E.sha256(temp,cancel)!=before: raise IOError('La imagen dividida cambió.')
                    E.check(cancel); temp.rename(dst)
                finally: temp.unlink(missing_ok=True)
                report['partes']=parts; rows.append({'archivo':str(dst.relative_to(case)),'sha256':before,'bytes':image.stat().st_size,'procedencia':'concatenacion_verificada'})
            elif kind=='ewf':
                parts=sorted(ewf.series_on_disk(source),key=lambda p:(len(p.suffix),p.suffix.upper())); ewf.validate_segments(parts,source)
                for p in parts: add(p,case/'evidencia'/p.name,p.name,'imagen_EWF','copia_contenedor')
                if ewf.series_on_disk(source)!=set(parts): raise IOError('Cambió la serie EWF.')
                report['notas'].append('Se copiaron los contenedores E01 existentes; no se validó su flujo lógico interno.')
            elif kind=='sparse':
                sub=step('Expandir Android Sparse',lambda:sparse.expand(source,case,log,cancel)); report['importar_autopsy']=str((sub/'expandida.raw').relative_to(case)); report['notas'].append('Sparse expandido: rangos DONT_CARE representados por ceros desconocidos.')
            else: add(source,case/'evidencia'/source.name,source.name,'imagen_RAW','copia_local')
        else:
            working=image if kind=='split' else source
            if kind=='ewf': working=step('Exportar E01 a RAW',lambda:ewf.export(source,case,log,cancel))/'imagen.raw'
            if kind=='sparse': working=step('Expandir Android Sparse',lambda:sparse.expand(source,case,log,cancel))/'expandida.raw'
            result=step('Recuperación por firmas del perfil',lambda:E.carve_image(working,case,cap,hits,log,cancel,kinds=PROFILES[profile][2]))
            report['hallazgos']=str((result/'hallazgos.csv').relative_to(case))
            with (result/'hallazgos.csv').open(encoding='utf-8-sig',newline='') as f:
                for r in csv.DictReader(f):
                    rows.append({'ruta_origen':'offset '+r['offset_hex'],'archivo':str((result/r['archivo']).relative_to(case)),'categoria':r['tipo'],'procedencia':'candidato_por_firma','bytes':int(r['bytes']),'sha256':r['sha256']})
            if profile=='sqlite':
                for db in sorted((result/'recuperados').glob('*.sqlite')): step('Laboratorio SQLite: '+db.name,lambda db=db:sqlite_lab.run(db,case,config,log,cancel))
            if profile=='all': step('Catálogo de candidatos',lambda:advanced.catalog(result/'recuperados',case,log,cancel))
        if profile=='acquire':
            report.setdefault('importar_autopsy','evidencia')
            (case/'IMPORTAR_EN_AUTOPSY.txt').write_text('Autopsy > Add Data Source.\n'+('Logical Files: selecciona evidencia (carpeta).\n' if kind in ('folder','usb') else 'Disk Image or VM File: selecciona el RAW o primer E01 indicado en perfil.json o en evidencia.\n')+'No es un proyecto de Autopsy ni una imagen física del teléfono. Conserva manifiesto y origen. Si el estado es parcial o error, no uses como adquisición completa.\n',encoding='utf-8')
        if errors: status='parcial'
    except E.Cancelled: status='cancelado'
    except Exception as exc: status='error'; errors.append(str(exc)); log(str(exc))
    finally:
        for item in steps:
            if item['estado']=='en_proceso': item['estado']=status
        report['estado']=status; save()
        with (case/'manifiesto_perfil.csv').open('w',encoding='utf-8-sig',newline='') as f:
            fields=['ruta_origen','archivo','categoria','procedencia','bytes','sha256','mtime_ns_origen']; w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows({k:E.csv_text(v) if isinstance(v,str) else v for k,v in row.items()} for row in rows)
        E.end_case(case,status,perfil=profile,archivos=len(rows),etapas=len(steps),errores=len(errors)); log('Perfil terminado: '+status)
    return case
