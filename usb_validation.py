"""Opt-in physical test using only a named, synthetic file prepared by the owner.
Never creates, modifies or deletes a file on the phone. No private directories.
"""
import hashlib,tempfile,json
from pathlib import Path
import acquisition_resume as A,engine as E
NAME='Download/AFS_USB_TEST.bin'
DATA=bytes(range(256))*4096

def run(adapter,cancel=None):
    expected=hashlib.sha256(DATA).hexdigest();cut=345678
    if adapter.stat(NAME,cancel)[0]!=len(DATA) or adapter.digest(NAME,cancel)!=expected:raise ValueError('El archivo sintético no coincide. No se analizarán otros archivos.')
    with tempfile.TemporaryDirectory(prefix='afs_usb_fixture_') as d:
        target=Path(d)/'fixture.part';target.write_bytes(DATA[:cut]);E.check(cancel)
        if adapter.prefix_digest(NAME,cut,cancel)!=E.sha256(target,cancel):raise IOError('Prefijo diferente.')
        adapter.pull_from(NAME,target,cut,len(DATA),cancel)
        if target.stat().st_size!=len(DATA) or E.sha256(target,cancel)!=expected or adapter.digest(NAME,cancel)!=expected:raise IOError('La reanudación o el origen no coinciden.')
    return {'estado':'correcto','bytes':len(DATA),'prefijo':cut,'sha256':expected,'identidad':adapter.identity,'alcance':'Prueba de transferencia reanudada de un archivo sintético. No demuestra desconexión física, acceso privado ni compatibilidad universal.'}
