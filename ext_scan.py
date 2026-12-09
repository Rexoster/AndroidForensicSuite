"""Bounded metadata inventory of an authorized local EXT4 image. No file contents exported."""
import csv
from pathlib import Path
import engine as E
import evidence
from ext_recovery import ExtVolume, MAX_BYTES
from fs_metadata import u

FIELDS=('inodo','tamano_bytes','dtime_raw','estado','extents','motivo')
MAX_SCAN=2_000_000
MAX_CANDIDATES=2000

def scan_volume(volume, emit, start=1, limit=MAX_SCAN, max_candidates=MAX_CANDIDATES, log=lambda s:None):
    if not 1<=start<=volume.count or not 1<=limit<=MAX_SCAN or not 1<=max_candidates<=MAX_CANDIDATES:
        raise ValueError('Rango de inventario inválido.')
    stop=min(volume.count+1,start+limit)
    report=dict(inodos_totales=volume.count,desde_inodo=start,hasta_exclusivo=stop,examinados=0,asignados=0,libres=0,omitidos=0,candidatos=0,coherentes=0,rechazados=0,siguiente_inodo=start,grupos_omitidos=0)
    n=start
    while n<stop:
        E.check(volume.cancel)
        g,i=divmod(n-1,volume.ipg)
        end=min(stop,(g+1)*volume.ipg+1)
        try:
            _,_,table,_=volume.group(g); bitmap=volume.bitmap(g,True)
        except ValueError as exc:
            report['omitidos']+=end-n; report['grupos_omitidos']+=1; n=end; report['siguiente_inodo']=n
            log(f'Grupo {g} omitido: {exc}'); continue
        while n<end:
            E.check(volume.cancel)
            # Read bounded batches rather than performing a disk seek per inode.
            count=min(end-n,max(1,(256*1024)//volume.inode_size))
            batch=volume.read(table*volume.block+i*volume.inode_size,count*volume.inode_size)
            for j in range(count):
                E.check(volume.cancel)
                idx=i+j; b=batch[j*volume.inode_size:(j+1)*volume.inode_size]
                report['examinados']+=1
                if bitmap[idx//8]&(1<<(idx%8)):
                    report['asignados']+=1
                else:
                    report['libres']+=1
                    size=u(b,4)+(u(b,108)<<32); dt=u(b,20)
                    if u(b,0,2)&0xf000==0x8000 and dt and size and u(b,32)&0x80000:
                        row=dict(inodo=n,tamano_bytes=size,dtime_raw=dt,estado='rechazado',extents=0,motivo='')
                        try:
                            plan=volume.plan(n)
                            if plan['asignado_segun_bitmap']: raise ValueError('Bitmap inconsistente durante inventario.')
                            row.update(estado='candidato_no_confirmado',extents=len(plan['extents']))
                            report['coherentes']+=1
                        except ValueError as exc:
                            row['motivo']=str(exc); report['rechazados']+=1
                        emit(row); report['candidatos']+=1
                n+=1; report['siguiente_inodo']=n
                if report['candidatos']>=max_candidates:
                    report['limite_alcanzado']='candidatos'; return report
            i+=count
        if g%64==0: log(f'EXT4: {report["examinados"]} inodos examinados; {report["candidatos"]} candidatos.')
    report['limite_alcanzado']='inodos' if n<=volume.count else None
    return report

def scan(source,output,offset=0,start=1,limit=MAX_SCAN,max_candidates=MAX_CANDIDATES,log=print,cancel=None):
    src=Path(source).absolute(); p=evidence.local_file(src.parent,src.name); E.separate(p,output); E.check(cancel)
    case=E.new_case(output,'ext4_inventario',p)
    provisional=case/'provisional.csv'
    report={'estado':'en_proceso','offset_particion_bytes':offset,'advertencia':'Inventario de metadatos; CRC32C en las estructuras verificadas cuando metadata_csum está habilitado. No exporta contenido; un candidato no demuestra pertenencia al archivo original. dtime_raw puede tener otros significados; no es una fecha confirmada.'}
    try:
        report['sha256_origen_inicial']=E.sha256(p,cancel)
        with p.open('rb') as f, provisional.open('x',encoding='utf-8-sig',newline='') as out:
            w=csv.DictWriter(out,fieldnames=FIELDS); w.writeheader()
            volume=ExtVolume(f,offset,p.stat().st_size,cancel)
            report.update(scan_volume(volume,w.writerow,start,limit,max_candidates,log))
        report['sha256_origen_final']=E.sha256(p,cancel)
        if report['sha256_origen_final']!=report['sha256_origen_inicial']: raise ValueError('El origen cambió durante el inventario.')
        report['sha256_csv']=E.sha256(provisional,cancel)
        provisional.rename(case/'candidatos_ext4.csv')
        report['estado']='completo' if report['siguiente_inodo']>report['inodos_totales'] and not report['omitidos'] and start==1 else 'parcial'
        E.end_case(case,report['estado']); log('Inventario terminado: '+report['estado'])
    except E.Cancelled: report['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as exc: report.update(estado='error',error=str(exc)); E.end_case(case,'error',error=str(exc)); log(str(exc))
    finally:
        provisional.unlink(missing_ok=True); E.jsonwrite(case/'inventario_ext4.json',report)
    return case


def recover_batch(source,output,offset=0,start=1,limit=MAX_SCAN,max_candidates=100,max_total_bytes=1024**3,log=print,cancel=None):
    """Inventory and bounded export of coherent residual inodes in a single pass.
    Candidates are not certified deleted files. No writes to the source image.
    """
    import shutil
    if not 1<=max_total_bytes<=4*1024**3: raise ValueError('Límite de exportación inválido.')
    src=Path(source).absolute(); p=evidence.local_file(src.parent,src.name); E.separate(p,output); E.check(cancel)
    case=E.new_case(output,'ext4_lote',p); stage=case/'provisional'; stage.mkdir()
    report={'estado':'en_proceso','exportados':[],'no_exportados':[],'bytes_exportados':0,'advertencia':'Candidatos residuales no confirmados; bloques libres no demuestran pertenencia histórica. Los huecos lógicos se representan con ceros.'}
    try:
        initial=E.sha256(p,cancel); report['sha256_origen_inicial']=initial
        with p.open('rb') as f:
            volume=ExtVolume(f,offset,p.stat().st_size,cancel)
            def emit(row):
                E.check(cancel); inode=row['inodo']; size=row['tamano_bytes']
                if row['estado']!='candidato_no_confirmado':
                    report['no_exportados'].append(row); return
                if size>max_total_bytes-report['bytes_exportados'] or size>shutil.disk_usage(stage).free:
                    report['no_exportados'].append({**row,'motivo':'Límite de salida o espacio libre'}); return
                name=f'inodo_{inode}.bin'; target=stage/name
                try:
                    plan=volume.plan(inode)
                    if plan['asignado_segun_bitmap']: raise ValueError('Inodo ahora asignado.')
                    digest=volume.export(plan,target)
                    if target.stat().st_size!=size or E.sha256(target,cancel)!=digest: raise ValueError('Derivado inconsistente.')
                    report['exportados'].append({**plan,'archivo':'candidatos/'+name,'sha256':digest,'estado':'candidato_residual_no_confirmado'})
                    report['bytes_exportados']+=size
                except (ValueError,OSError) as exc:
                    target.unlink(missing_ok=True); report['no_exportados'].append({**row,'motivo':str(exc)})
            report['inventario']=scan_volume(volume,emit,start,limit,max_candidates,log)
        final=E.sha256(p,cancel); report['sha256_origen_final']=final
        if initial!=final: raise IOError('La imagen de origen cambió durante el análisis.')
        E.check(cancel); stage.rename(case/'candidatos')
        inv=report['inventario']; report['estado']='completo' if start==1 and inv['siguiente_inodo']>inv['inodos_totales'] and not inv['omitidos'] and not report['no_exportados'] else 'parcial'
        E.end_case(case,report['estado'],candidatos_exportados=len(report['exportados']),origen_sin_cambios=True)
    except E.Cancelled:
        report.update(estado='cancelado',exportados=[],bytes_exportados=0); E.end_case(case,'cancelado')
    except Exception as exc:
        report.update(estado='error',error=str(exc),exportados=[],bytes_exportados=0); E.end_case(case,'error',error=str(exc))
    finally:
        if stage.exists(): shutil.rmtree(stage)
        E.jsonwrite(case/'recuperacion_ext4_lote.json',report)
    return case
