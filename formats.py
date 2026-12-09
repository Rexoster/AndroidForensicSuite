"""Bounded structural carving. Results are candidates, not proof of deletion."""
import struct

def riff_end(f, start, cap, cancel, check):
    f.seek(start); h=f.read(12)
    if len(h)!=12 or h[:4]!=b'RIFF': return None,None
    kind={b'WAVE':'wav',b'WEBP':'webp',b'AVI ':'avi'}.get(h[8:12]); n=int.from_bytes(h[4:8],'little')+8
    if not kind or not 20<=n<=cap: return None,None
    pos=start+12; end=start+n; chunks=set()
    while pos+8<=end:
        check(cancel); f.seek(pos); h=f.read(8)
        if len(h)!=8: return None,None
        k=h[:4]; length=int.from_bytes(h[4:],'little'); chunks.add(k); pos+=8+length+(length%2)
        if pos>end: return None,None
    valid={'wav':{b'fmt ',b'data'}<=chunks,'webp':bool(chunks&{b'VP8 ',b'VP8L',b'ANMF'}),'avi':b'LIST' in chunks}[kind]
    return (end,kind) if valid and pos==end else (None,None)

def gif_end(f,start,cap,cancel,check):
    f.seek(start); h=f.read(13); end=start+cap
    if len(h)!=13 or h[:6] not in (b'GIF87a',b'GIF89a') or not all(struct.unpack('<HH',h[6:10])): return None
    if h[10]&128: f.seek(3*(2**((h[10]&7)+1)),1)
    images=0
    def blocks():
        while f.tell()<end:
            check(cancel); b=f.read(1)
            if not b: return False
            if b==b'\0': return True
            f.seek(b[0],1)
        return False
    while f.tell()<end:
        check(cancel); b=f.read(1)
        if b==b';': return f.tell() if images else None
        if b==b'!':
            if not f.read(1) or not blocks(): return None
        elif b==b',':
            d=f.read(9)
            if len(d)!=9: return None
            if d[8]&128: f.seek(3*(2**((d[8]&7)+1)),1)
            code=f.read(1)
            if not code or not 2<=code[0]<=8 or not blocks(): return None
            images+=1
        else: return None
    return None

def mp4_end(f,start,cap,cancel,check):
    """Conservative contiguous ISO BMFF candidate, including initialized moof/mdat pairs."""
    if start<0: return None
    pos=start; end=start+cap; seen=set(); last=None
    allowed={b'ftyp',b'moov',b'mdat',b'free',b'skip',b'wide',b'uuid',b'pdin',b'meta',b'moof',b'sidx',b'styp',b'mfra'}
    pending_fragment=False
    for _ in range(100000):
        check(cancel)
        if pos+8>end: break
        f.seek(pos); h=f.read(8)
        if len(h)!=8: break
        n,k=struct.unpack('>I4s',h); header=8
        if k not in allowed or (pos==start and k!=b'ftyp'): break
        if n==1:
            ext=f.read(8)
            if len(ext)!=8: break
            n=int.from_bytes(ext,'big'); header=16
        if not header<=n<=end-pos: break
        if k==b'ftyp':
            if pos!=start or n<header+8 or n>4096: break
            brand=f.read(4)
            if len(brand)!=4 or not all(32<=x<=126 for x in brand) or brand in (b'heic',b'heix',b'avif',b'mif1',b'hevc',b'msf1',b'avis'): break
        if k in (b'moov',b'mdat',b'moof') and n<=header: break
        if k==b'moof':
            if pending_fragment or b'moov' not in seen: break
            pending_fragment=True
        elif k==b'mdat': pending_fragment=False
        pos+=n; seen.add(k)
        if not pending_fragment and {b'ftyp',b'moov',b'mdat'}<=seen: last=pos
    return last

def sqlite_end(f,start,cap):
    f.seek(start); h=f.read(100)
    if len(h)!=100 or h[:16]!=b'SQLite format 3\0': return None
    page=int.from_bytes(h[16:18],'big'); page=65536 if page==1 else page
    count=int.from_bytes(h[28:32],'big')
    if not 512<=page<=65536 or page&(page-1) or h[18] not in (1,2) or h[19] not in (1,2) or h[21:24]!=bytes((64,32,32)) or h[24:28]!=h[92:96] or not 1<=count<=cap//page: return None
    return start+page*count


def ebml_element(f,pos,end):
    """Finite EBML element; unknown sizes deliberately rejected."""
    f.seek(pos)
    def vint(size):
        b=f.read(1)
        if not b or not b[0]: raise ValueError('VINT')
        n=9-b[0].bit_length()
        if n>(8 if size else 4) or f.tell()+n-1>end: raise ValueError('VINT')
        tail=f.read(n-1)
        if len(tail)!=n-1: raise ValueError('VINT')
        v=int.from_bytes(b+tail,'big')
        if size:
            v &= (1<<(7*n))-1
            if v==(1<<(7*n))-1: raise ValueError('unknown size')
        return v
    k=vint(False); n=vint(True); p=f.tell()
    if p+n>end: raise ValueError('size')
    return k,p,p+n


def ebml_end(f,start,cap,cancel,check):
    end=start+cap
    try:
        k,p,stop=ebml_element(f,start,end)
        if k!=0x1a45dfa3 or stop-p>4096: return None,None
        doc=None
        while p<stop:
            check(cancel); k,a,b=ebml_element(f,p,stop)
            if k==0x4282:
                f.seek(a); doc=f.read(b-a)
            p=b
        kind={b'webm':'webm',b'matroska':'mkv'}.get(doc)
        if not kind: return None,None
        k,p,stop=ebml_element(f,stop,end)
        if k!=0x18538067: return None,None
        seen=set()
        for _ in range(100000):
            check(cancel)
            if p==stop: break
            k,a,b=ebml_element(f,p,stop)
            if b>a: seen.add(k)
            p=b
        if p==stop and {0x1549a966,0x1654ae6b,0x1f43b675}<=seen: return stop,kind
    except ValueError: pass
    return None,None
