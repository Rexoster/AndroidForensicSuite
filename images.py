"""Read-only virtual concatenation of explicitly ordered regular files."""
import bisect, hashlib, io, os, stat
from pathlib import Path
from types import SimpleNamespace

class SplitImage:
    def __init__(self, paths):
        self.parts=tuple(Path(p).resolve(strict=True) for p in paths)
        if len(self.parts)<2 or len(set(self.parts))!=len(self.parts): raise ValueError('Selecciona dos o más partes distintas, en orden exacto.')
        self.sizes=[]; identities=set()
        for p in self.parts:
            st=p.stat()
            if not stat.S_ISREG(st.st_mode) or st.st_size<=0: raise ValueError('Cada parte debe ser un archivo regular no vacío.')
            ident=(st.st_dev,st.st_ino)
            if st.st_ino and ident in identities: raise ValueError('Partes duplicadas físicamente.')
            identities.add(ident); self.sizes.append(st.st_size)
        self.starts=[0]
        for n in self.sizes: self.starts.append(self.starts[-1]+n)
    def __str__(self): return 'Imagen dividida: '+ ' | '.join(map(str,self.parts))
    def stat(self): return SimpleNamespace(st_size=self.starts[-1])
    def is_file(self): return True
    def open(self, mode='rb'):
        if mode!='rb': raise ValueError('Solo lectura')
        return io.BufferedReader(SplitReader(self),buffer_size=1024*1024)
    def check_sizes(self):
        if any(p.stat().st_size!=n for p,n in zip(self.parts,self.sizes)): raise IOError('Cambió el tamaño de una parte.')
    def manifest(self, hash_func, cancel):
        self.check_sizes(); result=[{'ruta':str(p),'offset':o,'bytes':n,'sha256':hash_func(p,cancel)} for p,o,n in zip(self.parts,self.starts,self.sizes)]; self.check_sizes(); return result

    def hash_manifest(self, check, cancel=None, progress=None, chunk_size=4*1024*1024):
        """Hash the virtual image and each part in one sequential pass."""
        if chunk_size<1: raise ValueError('Tamaño de bloque inválido.')
        self.check_sizes(); total=hashlib.sha256(); result=[]; done=0
        for p,offset,size in zip(self.parts,self.starts,self.sizes):
            check(cancel); part=hashlib.sha256(); remaining=size
            with p.open('rb') as f:
                before=os.fstat(f.fileno())
                if before.st_size!=size: raise IOError('Cambió el tamaño de una parte.')
                while remaining:
                    check(cancel); data=f.read(min(chunk_size,remaining))
                    if not data: raise IOError('Parte truncada durante cálculo SHA-256.')
                    total.update(data); part.update(data); remaining-=len(data); done+=len(data)
                    if progress: progress(done,self.starts[-1])
                after=os.fstat(f.fileno())
                if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino) or f.read(1):
                    raise IOError('Una parte cambió durante cálculo SHA-256.')
            result.append({'ruta':str(p),'offset':offset,'bytes':size,'sha256':part.hexdigest()})
        self.check_sizes(); check(cancel)
        return total.hexdigest(),result

class SplitReader(io.RawIOBase):
    def __init__(self, image): super().__init__(); self.image=image; self.pos=0; self.file=None; self.index=-1; image.check_sizes()
    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self,offset,whence=0):
        self._checkClosed(); pos=offset+({0:0,1:self.pos,2:self.image.starts[-1]}[whence]);
        if pos<0: raise ValueError('Offset negativo')
        self.pos=pos; return pos
    def readinto(self, buf):
        self._checkClosed(); view=memoryview(buf).cast('B'); written=0; image=self.image
        while written<len(view) and self.pos<image.starts[-1]:
            i=bisect.bisect_right(image.starts,self.pos)-1
            if i!=self.index:
                if self.file: self.file.close()
                self.file=image.parts[i].open('rb'); self.index=i
                if os.fstat(self.file.fileno()).st_size!=image.sizes[i]: raise IOError('Cambió el tamaño de una parte.')
            take=min(len(view)-written,image.starts[i+1]-self.pos)
            self.file.seek(self.pos-image.starts[i]); n=self.file.readinto(view[written:written+take])
            if not n: raise IOError('Parte truncada durante lectura.')
            self.pos+=n; written+=n
        return written
    def close(self):
        if self.file: self.file.close(); self.file=None
        super().close()
