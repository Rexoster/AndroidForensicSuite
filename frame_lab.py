"""Bounded extraction of actually decoded video frames, never inferred missing pixels."""
import math, struct, tempfile, zlib, shutil
from pathlib import Path
import engine as E
import multimedia as M
import video_lab as V

WIDTH, HEIGHT = M.WIDTH, M.HEIGHT
FRAME_BYTES = WIDTH * HEIGHT * 3
MAX_FRAMES = 24


def png_bytes(raw):
    if len(raw) != FRAME_BYTES:
        raise ValueError('Fotograma incompleto.')
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    rows = b''.join(b'\0' + raw[i:i+WIDTH*3] for i in range(0, len(raw), WIDTH*3))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', WIDTH, HEIGHT, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b'')


def extract(root, relative, output, config, start=0, interval=2, count=12, cancel=None):
    """Sample distinct decoded frames from a bounded time window; retain complete partial output."""
    start, interval = float(start), float(interval)
    if not math.isfinite(start) or not 0 <= start <= 1e9 or not math.isfinite(interval) or not 1 <= interval <= 10 or type(count) is not int or not 1 <= count <= MAX_FRAMES:
        raise ValueError('Parámetros fuera de rango (intervalo 1–10 s, hasta 24 imágenes).')
    root = Path(root).resolve(strict=True); p = M.source_video(root, relative)
    E.separate(root, output); E.check(cancel)
    case = E.new_case(output, 'rescate_fotogramas', p)
    report = {'origen':str(p), 'inicio_solicitado_s':start, 'intervalo_minimo_s':interval, 'max_fotogramas':count,
              'advertencia':'Imágenes derivadas reescaladas; el orden es de decodificación de salida, no una prueba de tiempo exacto ni de borrado. No se inventan fotogramas perdidos.', 'fotogramas':[]}
    try:
        initial = E.sha256(p, cancel); report['sha256_origen_inicial'] = initial
        with tempfile.TemporaryDirectory(dir=case) as work:
            raw = Path(work)/'frames.rgb'
            # Select decoded frames instead of fps resampling, which can duplicate frames.
            filt = f"select=isnan(prev_selected_t)+gte(t-prev_selected_t\\,{interval}),scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1"
            cmd = [*V.ffargs(config),'-ss',str(start),'-fflags','+discardcorrupt',*M.input_args(p),'-t',str(min(240, interval*count+interval)), '-map','0:v:0','-an','-sn','-dn','-filter_threads','1','-vf',filt,'-fps_mode','passthrough','-frames:v',str(count),'-c:v','rawvideo','-threads','1','-pix_fmt','rgb24','-f','rawvideo','-n',str(raw)]
            code,_,err = V.run(cmd,cancel,120,raw,cap=count*FRAME_BYTES+1)
            report.update(codigo_motor=code,avisos_motor=err[-16000:])
            if not raw.exists(): raise ValueError('No se decodificaron fotogramas.')
            n, remainder = divmod(raw.stat().st_size, FRAME_BYTES)
            report['bytes_finales_incompletos_descartados'] = remainder
            if not 1 <= n <= count: raise ValueError('No hay fotogramas completos dentro del límite.')
            staged = Path(work)/'fotogramas'; staged.mkdir()
            with raw.open('rb') as stream:
                for i in range(n):
                    E.check(cancel); name=f'fotograma_{i+1:03}.png'; out=staged/name
                    out.write_bytes(png_bytes(stream.read(FRAME_BYTES)))
                    report['fotogramas'].append({'orden':i+1,'archivo':'fotogramas/'+name,'sha256':E.sha256(out,cancel),'ancho':WIDTH,'alto':HEIGHT})
            final = E.sha256(p,cancel); report['sha256_origen_final']=final
            if final != initial: raise ValueError('El archivo de origen cambió durante la extracción.')
            E.check(cancel); staged.rename(case/'fotogramas')
        report['estado'] = 'parcial_decodificable' if code or remainder or err.strip() else 'fotogramas_decodificados'
        E.end_case(case,'parcial' if report['estado']=='parcial_decodificable' else 'completo')
    except E.Cancelled:
        report['estado']='cancelado'; report['fotogramas']=[]; shutil.rmtree(case/'fotogramas',ignore_errors=True); E.end_case(case,'cancelado')
    except Exception as exc:
        report['estado']='error'; report['error']=str(exc); report['fotogramas']=[]; shutil.rmtree(case/'fotogramas',ignore_errors=True); E.end_case(case,'error',error=str(exc))
    E.jsonwrite(case/'fotogramas.json',report)
    return case, report
