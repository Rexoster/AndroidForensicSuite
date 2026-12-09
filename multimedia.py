"""Bounded local visual previews of authorized media copies, using installed FFmpeg."""
import math, os, shutil, subprocess, tempfile, time
from pathlib import Path
import engine as E
import evidence

DEMUX={'.mp4':'mov','.mov':'mov','.3gp':'mov','.m4v':'mov','.avi':'avi','.mkv':'matroska','.webm':'matroska'}
WIDTH,HEIGHT,FPS,SECONDS=480,270,4,8
FRAME=WIDTH*HEIGHT*3


def executable(config=None,name='ffmpeg'):
    config=config or {}
    probe=config.get('ffprobe') or shutil.which('ffprobe')
    candidates=[config.get(name),str(Path(probe).with_name(name+('.exe' if os.name=='nt' else ''))) if probe else None,shutil.which(name)]
    for p in candidates:
        if p and Path(p).is_file(): return str(Path(p).resolve())
    raise ValueError(f'No se encuentra {name}; instala FFmpeg en el centro de dependencias.')


def source_video(root,relative):
    p=evidence.local_file(root,relative)
    if p.suffix.lower() not in DEMUX: raise ValueError('Formato no admitido en el visor de video.')
    return p


def input_args(p):
    # Do not auto-detect playlist/concat demuxers from untrusted content.
    return ['-protocol_whitelist','file','-f',DEMUX[p.suffix.lower()],'-i',str(p)]


def frames(root,relative,program,start=0,clip=False,cancel=None):
    E.check(cancel)
    p=source_video(root,relative)
    start=float(start)
    if not math.isfinite(start) or not 0<=start<=1e9: raise ValueError('Tiempo inválido.')
    exe=executable({'ffmpeg':program}); count=FPS*SECONDS if clip else 1
    filt=f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1'
    if clip: filt=f'fps={FPS},'+filt
    cmd=[exe,'-hide_banner','-loglevel','error','-nostdin','-max_alloc','134217728','-threads','1','-ss',str(start),*input_args(p),'-map','0:v:0','-an','-sn','-dn','-filter_threads','1','-vf',filt,'-frames:v',str(count),'-c:v','rawvideo','-threads','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1']
    with tempfile.TemporaryFile() as out:
        proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.DEVNULL,shell=False)
        t=time.monotonic()
        try:
            while proc.poll() is None:
                E.check(cancel)
                if time.monotonic()-t>45: raise TimeoutError('Vista previa excedió 45 segundos.')
                if os.fstat(out.fileno()).st_size>count*FRAME: raise ValueError('Salida excesiva.')
                time.sleep(.05)
            out.seek(0); data=out.read(count*FRAME+1)
            if proc.returncode or not data or len(data)%FRAME or len(data)>count*FRAME: raise ValueError('No se pudo decodificar el segmento de video solicitado.')
            return [f'P6\n{WIDTH} {HEIGHT}\n255\n'.encode()+data[i:i+FRAME] for i in range(0,len(data),FRAME)]
        finally:
            if proc.poll() is None: proc.kill(); proc.wait()


def playback(root,relative,program):
    p=source_video(root,relative); exe=executable({'ffplay':program},'ffplay')
    return subprocess.Popen([exe,'-hide_banner','-loglevel','error','-autoexit','-max_alloc','134217728',*input_args(p)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,shell=False)
