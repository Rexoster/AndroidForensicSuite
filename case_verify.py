"""Check recovered files against the local carving manifest. No content extraction."""
import csv, re, os
from pathlib import Path
import engine as E
import evidence

FIELDS=('ruta','estado','bytes_esperados','bytes_actuales','sha256_esperado','sha256_actual','detalle')
MAX_ROWS=1_000_000


def inspect(root,emit,cancel=None,log=lambda _:None):
    root=Path(root).resolve(strict=True)
    manifest=evidence.local_file(root,'hallazgos.csv')
    if manifest.stat().st_size>512*1024*1024: raise ValueError('Manifiesto superior al límite de 512 MiB.')
    original=E.sha256(manifest,cancel)
    counts={k:0 for k in ('verificado','modificado','faltante','invalido','sin_registro')}; seen=set()
    def record(path,state,expected='',size='',digest='',actual='',detail=''):
        counts[state]+=1
        emit(dict(zip(FIELDS,(E.csv_text(path),state,expected,size,digest,actual,E.csv_text(detail)))))
    with manifest.open('r',encoding='utf-8-sig',newline='') as stream:
        rows=csv.DictReader(stream)
        if not rows.fieldnames or not {'archivo','bytes','sha256'}<=set(rows.fieldnames): raise ValueError('Columnas de manifiesto incorrectas.')
        for i,row in enumerate(rows,1):
            E.check(cancel)
            if i>MAX_ROWS: raise ValueError('Manifiesto supera el límite de filas.')
            name=row.get('archivo') or ''; digest=row.get('sha256') or ''; size=row.get('bytes') or ''
            # The carving engine writes flat, hexadecimal names under recuperados.
            canonical=name.replace('\\','/')
            if not re.fullmatch(r'recuperados/[0-9a-f]{16}\.[a-z0-9]+',canonical) or canonical in seen or not re.fullmatch(r'[0-9a-fA-F]{64}',digest) or not re.fullmatch(r'[0-9]{1,20}',size):
                record(name,'invalido',detail='Ruta, hash, tamaño o duplicado inválido.');continue
            seen.add(canonical); expected=int(size); digest=digest.lower()
            try:
                p=evidence.local_file(root,canonical)
                before=p.stat(); actual=E.sha256(p,cancel); after=p.stat()
                stable=(before.st_size,before.st_mtime_ns,before.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino)
                state='verificado' if stable and after.st_size==expected and actual==digest else 'modificado'
                record(canonical,state,expected,after.st_size,digest,actual,'' if stable else 'El archivo cambió durante la lectura.')
            except FileNotFoundError: record(canonical,'faltante',expected,digest=digest)
            except (OSError,ValueError) as exc: record(canonical,'invalido',expected,digest=digest,detail=str(exc))
            if i%1000==0: log(f'Verificación: {i:,} registros.')
    recovered=root/'recuperados'
    if recovered.is_symlink() or (recovered.exists() and getattr(recovered.lstat(),'st_file_attributes',0)&0x400):
        record('recuperados','invalido',detail='No se siguen enlaces.')
    elif recovered.is_dir():
        for _,entry in enumerate(recovered.iterdir()):
            E.check(cancel)
            if _>=MAX_ROWS: raise ValueError('Demasiadas entradas en recuperados.')
            name='recuperados/'+entry.name
            if name not in seen: record(name,'sin_registro',detail='Entrada no incluida en el manifiesto; no se abre.')
    after=E.sha256(manifest,cancel)
    if original!=after: raise ValueError('El manifiesto cambió durante la verificación.')
    return {'conteos':counts,'sha256_manifiesto':original,'coincidencia':not any(counts[k] for k in counts if k!='verificado'),
            'nota':'Compara contra el manifiesto local; no acredita autenticidad, origen histórico ni que el manifiesto no haya sido modificado previamente.'}


def run(source,output,log=print,cancel=None):
    source=Path(source).resolve(strict=True); E.separate(source,output); E.check(cancel)
    case=E.new_case(output,'verificacion_candidatos',source); tmp=case/'provisional.csv'
    result={'estado':'en_proceso'}
    try:
        with tmp.open('x',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader()
            result.update(inspect(source,writer.writerow,cancel,log))
        E.check(cancel); result['sha256_informe']=E.sha256(tmp,cancel);tmp.rename(case/'verificacion.csv')
        result['estado']='completo' if result['coincidencia'] else 'completo_con_errores'
    except E.Cancelled:result['estado']='cancelado'
    except Exception as exc:result.update(estado='error',error=str(exc));log(str(exc))
    finally:
        tmp.unlink(missing_ok=True);E.jsonwrite(case/'verificacion.json',result);E.end_case(case,result['estado']);log('Verificación: '+result['estado'])
    return case
