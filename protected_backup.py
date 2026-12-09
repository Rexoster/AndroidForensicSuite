"""Password protected portable backup. Active projects remain ordinary local files.
Uses cryptography's AES-256-GCM and scrypt, not a home-grown cipher.
"""
import hashlib, os, shutil, tempfile, struct
from pathlib import Path
import engine as E, projects as P, project_tools as T
MAGIC=b'AFSENC01'; EXT='.afssecure'; HEADER=struct.Struct('>8s16s12sQ'); LIMIT=(1<<36)-32

def crypto():
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.exceptions import InvalidTag
    except ImportError as exc:raise RuntimeError('Instala cryptography en el entorno de AFS: python -m pip install cryptography') from exc
    return Cipher,algorithms,modes,InvalidTag

def key(password,salt):
    if not isinstance(password,str) or not password or len(password)>1024:raise ValueError('Contraseña inválida.')
    return hashlib.scrypt(password.encode('utf-8'),salt=salt,n=2**15,r=8,p=1,dklen=32,maxmem=128*2**20)

def encrypt(source,target,password,cancel=None):
    C,A,M,_=crypto();source=P.no_links(source);target=P.no_links(target)
    if target.exists():raise FileExistsError('Destino existente.')
    size=source.stat().st_size
    if size>LIMIT:raise ValueError('Este formato admite hasta aproximadamente 64 GiB por respaldo.')
    salt=os.urandom(16);nonce=os.urandom(12);header=HEADER.pack(MAGIC,salt,nonce,size)
    enc=C(A.AES(key(password,salt)),M.GCM(nonce)).encryptor();enc.authenticate_additional_data(header)
    created=False
    try:
        with source.open('rb') as f,target.open('xb') as out:
            created=True;out.write(header);count=0
            while b:=f.read(4*E.MIB):E.check(cancel);count+=len(b);out.write(enc.update(b))
            if count!=size:raise IOError('Tamaño del respaldo cambió.')
            out.write(enc.finalize());out.write(enc.tag);out.flush();os.fsync(out.fileno())
        E.check(cancel);return target
    except BaseException:
        if created:target.unlink(missing_ok=True)
        raise

def decrypt(source,target,password,cancel=None):
    C,A,M,InvalidTag=crypto();source=P.no_links(source);target=P.no_links(target);created=False
    try:
        with source.open('rb') as f:
            header=f.read(HEADER.size)
            if len(header)!=HEADER.size:raise ValueError('Cabecera incompleta.')
            magic,salt,nonce,size=HEADER.unpack(header)
            if magic!=MAGIC or size>LIMIT or source.stat().st_size!=HEADER.size+size+16:raise ValueError('Formato cifrado inválido.')
            if shutil.disk_usage(target.parent).free<size:raise OSError('Espacio insuficiente para descifrar.')
            f.seek(HEADER.size+size);tag=f.read(16);f.seek(HEADER.size)
            dec=C(A.AES(key(password,salt)),M.GCM(nonce,tag)).decryptor();dec.authenticate_additional_data(header)
            with target.open('xb') as out:
                created=True;remaining=size
                while remaining:
                    E.check(cancel);b=f.read(min(4*E.MIB,remaining))
                    if not b:raise IOError('Respaldo truncado.')
                    remaining-=len(b);out.write(dec.update(b))
                try:out.write(dec.finalize())
                except InvalidTag as exc:raise ValueError('Contraseña incorrecta o respaldo alterado.') from exc
                out.flush();os.fsync(out.fileno())
        E.check(cancel);return target
    except BaseException:
        if created:target.unlink(missing_ok=True)
        raise

def backup(project,target,password,cancel=None):
    target=P.no_links(target)
    if target.suffix.lower()!=EXT or target.exists() or project.root.resolve() in target.resolve().parents:raise ValueError('Selecciona un .afssecure nuevo fuera del proyecto.')
    crypto()
    with tempfile.TemporaryDirectory(prefix='afs_secure_',dir=target.parent) as tmp:
        root=Path(tmp);plain=T.backup(project,root/'work.afsbackup',cancel,log=lambda _:None);enc=encrypt(plain,root/'work.afssecure',password,cancel)
        # Read back and authenticate before publishing. Temporary plaintext is removed on normal exit.
        check=decrypt(enc,root/'verify.afsbackup',password,cancel)
        if E.sha256(check,cancel)!=E.sha256(plain,cancel):raise IOError('Verificación de cifrado fallida.')
        if target.exists():raise FileExistsError('Destino ocupado.')
        enc.rename(target)
    return target

def restore(source,parent,password,cancel=None):
    parent=P.no_links(parent)
    with tempfile.TemporaryDirectory(prefix='afs_secure_',dir=parent) as tmp:
        plain=decrypt(source,Path(tmp)/'work.afsbackup',password,cancel)
        return T.restore(plain,parent,cancel,log=lambda _:None)
