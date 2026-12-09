"""Generate exact wheel hash lock from official PyPI metadata before installing."""
import hashlib,json,re,sys,urllib.request,urllib.parse
from pathlib import Path
from pip._vendor.packaging.utils import parse_wheel_filename

def safe(url):
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or p.hostname not in {'pypi.org','files.pythonhosted.org'} or p.username or p.password or p.port not in (None,443):raise ValueError('Origen no autorizado')
    return url
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return super().redirect_request(req,fp,code,msg,headers,safe(newurl))
def lock(folder,out):
    opener=urllib.request.build_opener(Redirect());lines=[];seen=set()
    for p in sorted(folder.iterdir()):
        if p.suffix!='.whl' or not p.is_file() or p.is_symlink():raise ValueError('Solo wheels regulares')
        name,v,_,_=parse_wheel_filename(p.name);version=str(v)
        if name in seen:raise ValueError('Versiones duplicadas')
        seen.add(name)
        url=f'https://pypi.org/pypi/{name}/{version}/json'
        with opener.open(safe(url),timeout=30) as response:
            safe(response.geturl());raw=response.read(8*1024**2+1)
            if len(raw)>8*1024**2:raise ValueError('Metadatos excesivos')
        meta=json.loads(raw); items=[x for x in meta['urls'] if x['filename']==p.name and not x.get('yanked') and x['packagetype']=='bdist_wheel']
        if len(items)!=1:raise ValueError('Wheel no publicada o retirada: '+p.name)
        x=items[0];safe(x['url'])
        with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
        if h!=x['digests']['sha256'] or p.stat().st_size!=x['size']:raise ValueError('Digest o tamaño distinto: '+p.name)
        lines.append(f'{name}=={version} --hash=sha256:{h}')
    if not lines:raise ValueError('Sin wheels')
    out.write_text('\n'.join(lines)+'\n',encoding='ascii')
if __name__=='__main__':lock(Path(sys.argv[1]),Path(sys.argv[2]))
