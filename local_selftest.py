"""Repeatable functional checks on generated, temporary fixtures only."""
import hashlib, json, platform, sqlite3, subprocess, tempfile, time, struct, zlib
from pathlib import Path
from contextlib import closing
import multimedia
import dependency_health


def run_checked(args, timeout=30):
    result=subprocess.run([str(x) for x in args], stdin=subprocess.DEVNULL,
        capture_output=True, timeout=timeout, check=False, shell=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8','replace')[-1000:] or f'Código {result.returncode}')
    return result.stdout


def sqlite_test(root):
    with closing(sqlite3.connect(root/'test.sqlite')) as db:
        db.execute('CREATE TABLE lab (v TEXT)')
        db.execute('INSERT INTO lab VALUES (?)',('prueba sintética',))
        db.commit()
        if db.execute('PRAGMA integrity_check').fetchone()!=('ok',): raise ValueError('integrity_check falló')
        if db.execute('SELECT v FROM lab').fetchone()!=('prueba sintética',): raise ValueError('Registro incorrecto')
    return 'SQLite: creación, escritura, lectura e integridad correctas.'


def video_test(root, config):
    ffmpeg=multimedia.executable(config,'ffmpeg'); ffprobe=multimedia.executable(config,'ffprobe')
    src=root/'lab.mp4'; dst=root/'lab.mkv'
    run_checked([ffmpeg,'-v','error','-nostdin','-f','lavfi','-i','testsrc2=size=96x64:rate=5:duration=1','-c:v','mpeg4','-threads','1',src])
    before=hashlib.sha256(src.read_bytes()).hexdigest()
    run_checked([ffmpeg,'-v','error','-nostdin','-protocol_whitelist','file','-i',src,'-map','0:v:0','-c','copy',dst])
    info=json.loads(run_checked([ffprobe,'-v','error','-protocol_whitelist','file','-select_streams','v:0','-count_frames','-show_entries','stream=width,height,nb_read_frames','-of','json',dst]))
    s=info['streams'][0]
    if (s['width'],s['height'],int(s['nb_read_frames']))!=(96,64,5): raise ValueError('Fotogramas o resolución incorrectos')
    run_checked([ffmpeg,'-v','error','-xerror','-nostdin','-protocol_whitelist','file','-i',dst,'-f','null','-'])
    if hashlib.sha256(src.read_bytes()).hexdigest()!=before: raise ValueError('Cambió el archivo sintético original')
    return 'MP4 → MKV, 5/5 fotogramas decodificados, original intacto.'


def sample_png():
    """A generated 1x1 RGB PNG; no external files or dependencies."""
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))
        +chunk(b'IDAT',zlib.compress(b'\x00\x22\x88\xcc'))+chunk(b'IEND',b''))


def pipeline_test(root):
    """Exercise actual application functions, on generated fixtures only."""
    import engine as E, images, case_verify
    work=root/'pipeline';work.mkdir()
    png=sample_png(); raw=b'LAB:'+png+b':END'; cut=7
    a=work/'part.001';b=work/'part.002';a.write_bytes(raw[:cut]);b.write_bytes(raw[cut:])
    source=images.SplitImage([a,b]); case=E.carve_image(source,work/'cases',log=lambda _:None)
    report=json.loads((case/'caso.json').read_text(encoding='utf-8'))
    if report['estado']!='completo' or not report['origen_sin_cambios'] or report['sha256_final']!=hashlib.sha256(raw).hexdigest():
        raise ValueError('Integridad de imagen dividida incorrecta.')
    files=list((case/'recuperados').iterdir())
    if len(files)!=1 or files[0].read_bytes()!=png: raise ValueError('PNG de prueba no coincide byte a byte.')
    audit=case_verify.inspect(case,lambda _:None)
    if not audit['coincidencia'] or audit['conteos']['verificado']!=1: raise ValueError('Verificación inicial fallida.')
    files[0].write_bytes(b'X'+png[1:])
    altered=case_verify.inspect(case,lambda _:None)
    if altered['coincidencia'] or altered['conteos']['modificado']!=1: raise ValueError('No detectó alteración de la copia sintética.')
    if a.read_bytes()+b.read_bytes()!=raw: raise ValueError('Cambió la imagen original sintética.')
    return 'PNG entre dos partes: coincidencia exacta; alteración posterior detectada; origen intacto.'


def exiftool_test(root, path):
    src=root/'metadata.png';src.write_bytes(sample_png());before=hashlib.sha256(src.read_bytes()).hexdigest()
    info=json.loads(run_checked([path,'-j','-FileType','-ImageWidth','-ImageHeight',src]))
    if len(info)!=1 or (info[0].get('FileType'),info[0].get('ImageWidth'),info[0].get('ImageHeight'))!=('PNG',1,1):
        raise ValueError('Metadatos de PNG sintético incorrectos.')
    if hashlib.sha256(src.read_bytes()).hexdigest()!=before: raise ValueError('Cambió PNG sintético.')
    return 'ExifTool: PNG 1 × 1 identificado; original intacto.'


def run(config=None, status=lambda _:None):
    config=dict(config or {}); results={}
    def check(name, fn, available=True):
        status(name); t=time.monotonic()
        if not available: state,detail='omitido','Dependencia no disponible.'
        else:
            try: detail=fn(); state='correcto'
            except Exception as exc: state,detail='error',str(exc)
        results[name]={'estado':state,'detalle':detail,'segundos':round(time.monotonic()-t,3)}
    with tempfile.TemporaryDirectory(prefix='afs_selftest_') as folder:
        root=Path(folder)
        check('SQLite',lambda:sqlite_test(root))
        check('Integridad RAW dividida',lambda:pipeline_test(root))
        import dependencies
        exif=dependencies.locate('exiftool',config)
        check('ExifTool',lambda:exiftool_test(root,exif),bool(exif))
        try:
            multimedia.executable(config,'ffmpeg'); multimedia.executable(config,'ffprobe'); has_video=True
        except (ValueError,OSError): has_video=False
        check('FFmpeg + FFprobe',lambda:video_test(root,config),has_video)
        import importlib.util
        def pillow():
            r=dependency_health.inspect('pillow','Módulo PIL')
            if r['estado']!='verificado': raise RuntimeError(r['detalle'])
            return r['detalle']
        check('Pillow',pillow,importlib.util.find_spec('PIL') is not None)
        import fixture_checks
        fixture_checks.register(check,root)
        cli=dependencies.locate('sqlitecli',config)
        check('SQLite .recover real',lambda:fixture_checks.sqlite_recover_test(root,cli),bool(cli))
    return {'tipo':'autoprueba_sintetica','sistema':platform.platform(),'resultados':results,'nota':'Solo usa archivos sintéticos temporales; no certifica compatibilidad forense; no prueba WinGet o FFplay; E01/EXT4/F2FS requieren herramientas de laboratorio. Las dependencias ausentes se omiten.'}


if __name__=='__main__':
    import setup_core, dependencies
    report=run(dependencies.effective_config())
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(1 if any(v['estado']=='error' for v in report['resultados'].values()) else 0)
