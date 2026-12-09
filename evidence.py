"""Bounded, local browsing of case files. No automatic execution; explicit bounded PNG/GIF previews."""
import os, stat
from pathlib import Path
import advanced


def iter_files(root):
    root=Path(root).resolve(strict=True)
    if not root.is_dir(): raise ValueError('Selecciona una carpeta de caso.')
    for folder,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not (Path(folder)/d).is_symlink() and not getattr(Path(folder)/d,'is_junction',lambda:False)() and not (getattr((Path(folder)/d).lstat(),'st_file_attributes',0)&0x400))
        for name in sorted(files):
            p=Path(folder)/name
            try:
                st=p.lstat()
                if not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400: continue
                rel=p.relative_to(root); kind,_=advanced.category(rel)
                if p.suffix.lower() in ('.json','.jsonl','.csv','.log','.txt'): kind='reporte'
                yield (str(rel),st.st_size,kind)
            except OSError: continue


def local_file(root,relative):
    root=Path(root).resolve(strict=True); rel=Path(relative)
    if rel.is_absolute() or '..' in rel.parts: raise ValueError('Ruta fuera del caso.')
    p=root/rel
    for parent in (p,*p.parents):
        if parent==root: break
        st=parent.lstat()
        if parent.is_symlink() or getattr(st,'st_file_attributes',0)&0x400: raise ValueError('No se siguen enlaces.')
    p=p.resolve(strict=True)
    if root not in p.parents or not p.is_file(): raise ValueError('Archivo fuera del caso.')
    return p


def preview(root,relative,limit=64*1024):
    p=local_file(root,relative)
    if p.suffix.lower() not in ('.json','.jsonl','.csv','.log','.txt'): raise ValueError('Vista previa solo de texto. No se ejecutan evidencias.')
    with p.open('rb') as f: data=f.read(limit+1)
    return data[:limit].decode('utf-8-sig',errors='replace').replace('\x00','␀'),len(data)>limit


def image_preview_data(root,relative,max_bytes=8*1024*1024,max_pixels=4_000_000):
    """Explicit, bounded PNG/GIF preview; decoder still needs a trusted environment."""
    p=local_file(root,relative)
    with p.open('rb') as f: data=f.read(max_bytes+1)
    if len(data)>max_bytes: raise ValueError('Imagen superior al límite de vista previa (8 MiB por defecto).')
    if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data)>=33 and data[8:16]==b'\x00\x00\x00\rIHDR':
        fmt='png'; w=int.from_bytes(data[16:20],'big'); h=int.from_bytes(data[20:24],'big')
    elif data[:6] in (b'GIF87a',b'GIF89a') and len(data)>=13:
        fmt='gif'; w=int.from_bytes(data[6:8],'little'); h=int.from_bytes(data[8:10],'little')
    else: raise ValueError('La vista interna admite únicamente PNG y GIF; no ejecuta archivos.')
    if not 0<w<=4096 or not 0<h<=4096 or w*h>max_pixels: raise ValueError('Dimensiones fuera del límite de vista previa.')
    return data,fmt,w,h


def pillow_preview(root,relative,max_bytes=16*1024*1024,max_pixels=12_000_000):
    """Bounded first-frame preview; never executes evidence or saves to source."""
    from PIL import Image
    import io, warnings
    p=local_file(root,relative)
    with p.open('rb') as f:data=f.read(max_bytes+1)
    if len(data)>max_bytes:raise ValueError('Imagen superior al límite de vista previa.')
    with warnings.catch_warnings():
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(data),formats=['JPEG','PNG','GIF','WEBP','BMP','TIFF']) as im:
                w,h=im.size
                if not 0<w<=8192 or not 0<h<=8192 or w*h>max_pixels:raise ValueError('Dimensiones fuera del límite.')
                im.thumbnail((720,540)); return im.convert('RGBA'),w,h
        except (Image.DecompressionBombWarning,Image.DecompressionBombError) as exc:raise ValueError('Imagen demasiado grande.') from exc
