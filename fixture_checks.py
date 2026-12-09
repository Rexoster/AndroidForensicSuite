"""Optional integration checks. Only generated temporary files, never devices."""
import hashlib, json, re, shutil, subprocess, importlib.util
from pathlib import Path


def tools():
    return {k:shutil.which(k) for k in ('mke2fs','debugfs','mkfs.f2fs','ewfacquirestream')}


def call(args, data=None):
    r=subprocess.run([str(a) for a in args],input=data,capture_output=True,timeout=90,check=False)
    if r.returncode: raise RuntimeError(r.stderr.decode('utf-8','replace')[-1500:] or f'Código {r.returncode}')
    return r.stdout


def ext4_test(root, mkfs, debugfs):
    import ext_recovery
    root=Path(root); files=root/'ext_files'; files.mkdir(); image=root/'ext_lab.img'
    payload=b'AFS synthetic test\x00'*1024; (files/'test.bin').write_bytes(payload)
    with image.open('xb') as f: f.truncate(32*1024**2)
    call([mkfs,'-q','-t','ext4','-F','-O','extent,filetype,64bit,metadata_csum','-d',files,image])
    text=call([debugfs,'-R','stat /test.bin',image]).decode('utf-8','replace')
    m=re.search(r'Inode:\s*(\d+)',text)
    if not m: raise RuntimeError('debugfs no identificó el inodo de prueba.')
    num=int(m.group(1)); before=hashlib.sha256(image.read_bytes()).hexdigest()
    case=ext_recovery.recover(image,root/'ext_cases',num,log=lambda _:None)
    result=json.loads((case/'ext4_inodo.json').read_text(encoding='utf-8'))
    if result['estado']!='derivado_actual' or (case/result['archivo']).read_bytes()!=payload:
        raise ValueError('No se recuperó el archivo sintético EXT4 exactamente: '+str(result.get('error','')))
    if hashlib.sha256(image.read_bytes()).hexdigest()!=before: raise ValueError('Cambió la imagen EXT4.')
    return 'Imagen EXT4 real: archivo sintético asignado exportado byte a byte, origen intacto.'


def f2fs_test(root, mkfs):
    import fs_metadata
    image=Path(root)/'f2fs_lab.img'
    with image.open('xb') as f: f.truncate(128*1024**2)
    call([mkfs,'-f',image])
    with image.open('rb') as f: data=fs_metadata.f2fs_details(f,0,image.stat().st_size)
    if not data or not data['copias_geometria_coincidente'] or not data['superbloque_primario']['geometria_coherente']:
        raise ValueError('Geometría F2FS real no reconocida correctamente.')
    return 'Imagen F2FS real: dos superbloques y geometría reconocidos; no prueba recuperación de archivos.'


def ewf_test(root, acquire):
    import ewf
    root=Path(root); data=bytes(range(256))*256; target=root/'ewf_lab'
    call([acquire,'-q','-f','encase6','-B',len(data),'-t',target],data)
    image=target.with_suffix('.E01')
    if not image.is_file(): raise ValueError('La herramienta no creó E01.')
    before=hashlib.sha256(image.read_bytes()).hexdigest(); expected=hashlib.sha256(data).hexdigest()
    case=ewf.verify(image,root/'ewf_verify',log=lambda _:None)
    report=json.loads((case/'caso.json').read_text(encoding='utf-8'))
    if report['estado']!='completo' or report['sha256_flujo']!=expected or (case/'imagen.raw').exists(): raise ValueError('Verificación E01 real incorrecta.')
    export=ewf.export(image,root/'ewf_export',log=lambda _:None)
    if (export/'imagen.raw').read_bytes()!=data or hashlib.sha256(image.read_bytes()).hexdigest()!=before: raise ValueError('Exportación E01 incorrecta o imagen alterada.')
    return 'E01 real: digest interno, SHA-256 lógico y exportación exacta verificados; original intacto.'


def register(check, root):
    t=tools()
    check('EXT4 real',lambda:ext4_test(root,t['mke2fs'],t['debugfs']),bool(t['mke2fs'] and t['debugfs']))
    check('F2FS real',lambda:f2fs_test(root,t['mkfs.f2fs']),bool(t['mkfs.f2fs']))
    check('E01 real',lambda:ewf_test(root,t['ewfacquirestream']),bool(t['ewfacquirestream'] and importlib.util.find_spec('pyewf')))


def sqlite_recover_test(root, executable):
    import sqlite3, sqlite_lab
    from contextlib import closing
    root=Path(root); work=root/'sqlite_recover_fixture';work.mkdir()
    db=work/'synthetic.db'
    rows=[(i,'registro sintético '+str(i)) for i in range(1,101)]
    with closing(sqlite3.connect(db)) as con:
        con.execute('pragma page_size=1024')
        con.execute('create table fixture(id integer primary key, value text)')
        con.executemany('insert into fixture values(?,?)',rows)
        con.execute('create index fixture_idx on fixture(value)');con.commit()
        page=con.execute("select rootpage from sqlite_schema where name='fixture_idx'").fetchone()[0]
    # Corrupt only the secondary index root of our disposable synthetic fixture.
    with db.open('r+b') as f: f.seek((page-1)*1024);f.write(b'\xff')
    with closing(sqlite3.connect(db)) as con:
        try: healthy=con.execute('pragma integrity_check').fetchone()==('ok',)
        except sqlite3.DatabaseError: healthy=False
    if healthy: raise ValueError('Fixture no quedó corrupta.')
    before=hashlib.sha256(db.read_bytes()).hexdigest()
    # Run both CLI modes and verify exact rows in disposable lab databases.
    for ignore in (False,True):
        result=sqlite_lab.export_recover(db,work,executable,ignore_freelist=ignore)
        if result['estado']!='sql_candidato': raise ValueError('CLI .recover: '+str(result))
        # Replay only this synthetic fixture's SQL, never SQL from a user case.
        with closing(sqlite3.connect(work/f'reconstructed_{int(ignore)}.db')) as con:
            con.executescript((work/result['archivo']).read_text(encoding='utf-8'))
            if con.execute('pragma integrity_check').fetchone()!=('ok',): raise ValueError('Base reconstruida inválida.')
            if con.execute('select id,value from fixture order by id').fetchall()!=rows: raise ValueError('Registros sintéticos no coinciden.')
        if hashlib.sha256(db.read_bytes()).hexdigest()!=before: raise ValueError('Origen SQLite alterado.')
    return 'SQLite .recover real: 100/100 registros sintéticos en ambos modos, integrity_check correcto y origen intacto.'
