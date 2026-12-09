"""Build a Windows candidate and package verified runtime files for GitHub Releases."""
import os,sys,json,subprocess,shutil,zipfile,base64,re,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
import runtime_update as R
import engine
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

def identity():
    repo=R.repo_name(os.environ['GITHUB_REPOSITORY']);key=os.environ['AFS_PUBLIC_KEY'].strip().lower()
    if not re.fullmatch('[a-f0-9]{64}',key):raise ValueError('Configura AFS_PUBLIC_KEY (64 hex)')
    return repo,key

def freeze():
    if sys.platform!='win32' or sys.maxsize<=2**32:raise RuntimeError('Windows x64 requerido')
    repo,key=identity(); (ROOT/'release_identity.py').write_text(f'REPOSITORY = {repo!r}\nPUBLIC_KEY = {key!r}\n',encoding='utf-8')
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--noupx']
    extra=[]
    for n in ('Pillow','libewf-python','cryptography','cffi','pycparser'):extra.extend(['--copy-metadata',n])
    subprocess.run([*args,'--name','AndroidForensicSuite',*extra,'--hidden-import','pyewf','--hidden-import','PIL.ImageTk','--hidden-import','cryptography.hazmat.primitives.ciphers','app.py'],cwd=ROOT,check=True)
    subprocess.run([*args,'--name','AFSLauncher','launcher.py'],cwd=ROOT,check=True)
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/'check.json'; subprocess.run([str(ROOT/'dist/AndroidForensicSuite'/R.EXE),'--release-check',str(p),'--gui'],check=True,timeout=180)
        r=json.loads(p.read_text(encoding='utf-8'))
        if r.get('version')!=engine.VERSION or not r.get('congelado') or r.get('estado')!='correcto' or r.get('pruebas',{}).get('GUI')!=24:raise RuntimeError('EXE no validado')
        (ROOT/'dist'/'release-check.json').write_text(json.dumps(r,indent=2),encoding='utf-8')
    # Verify bundled modules in the source environment; frozen smoke also validates imports.
    R.tree(ROOT/'dist/AndroidForensicSuite')

def package():
    repo,key=identity(); private=Ed25519PrivateKey.from_private_bytes(bytes.fromhex(os.environ['AFS_PRIVATE_KEY'].strip()))
    if private.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()!=key:raise ValueError('Clave privada no coincide')
    v=engine.VERSION; R.version(v); prior=ROOT/'previous'/R.MANIFEST
    old=R.verified(prior.read_bytes(),key,repo) if prior.is_file() else None
    if old and R.version(old['version'])>=R.version(v):raise ValueError('Aumenta engine.VERSION antes de publicar')
    source=ROOT/'dist/AndroidForensicSuite'; files=R.tree(source); m={'format':R.FORMAT,'repository':repo,'version':v,'base':old['version'] if old else None,'files':files}
    raw=R.canonical({'manifest':m,'signature':base64.b64encode(private.sign(R.canonical(m))).decode('ascii')});R.verified(raw,key,repo)
    out=ROOT/'release';out.mkdir(exist_ok=False);(out/R.MANIFEST).write_bytes(raw);(source/R.MANIFEST).write_bytes(raw)
    def archive(name,names):
        with zipfile.ZipFile(out/name,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for n in sorted(names):z.write(source/n,n)
    archive(R.package_name(m),files)
    if old:archive(R.package_name(m,old['version']),[n for n,x in files.items() if old['files'].get(n)!=x])
    stage=ROOT/'installer_payload'; stage.mkdir(exist_ok=False)
    shutil.copytree(ROOT/'dist/AFSLauncher',stage/'launcher'); shutil.copytree(source,stage/'versions'/('v'+v))
    (stage/'active.json').write_bytes(R.canonical({'active':v,'previous':None,'highest':v}))
    # Package notices alongside application, not within signed runtime tree.
    shutil.copy2(ROOT/'LICENSES.md',stage/'LICENSES.md')
    shutil.copy2(ROOT/'dist/release-check.json',out/'release-check.json')
    for p in sorted(out.iterdir()):print(p.name,p.stat().st_size)

if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif sys.argv[1:]==['package']:package()
    else:raise SystemExit('freeze | package')
