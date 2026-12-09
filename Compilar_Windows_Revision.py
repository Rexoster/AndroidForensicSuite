"""Build candidate only. Requires independently reviewed sources and Windows toolchain.
No downloads, no AV changes, no automatic execution of the resulting installer.
"""
import argparse
import importlib.metadata as md
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import hashlib

ROOT=Path(__file__).resolve().parent
BUNDLE=('Pillow','libewf-python','cryptography','cffi','pycparser')

def command():
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--noupx','--name','AndroidForensicSuite']
    for name in BUNDLE: args.extend(['--copy-metadata',name])
    args.extend(['--hidden-import','pyewf','--hidden-import','PIL.ImageTk','--hidden-import','cryptography.hazmat.primitives.ciphers','app.py'])
    return args

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--revision-aprobada', action='store_true', help='Revisión externa de código y dependencias completada; no sustituye aprobación antivirus.')
    p.add_argument('--registro-revision',type=Path,required=True,help='Informe independiente existente, sin datos personales.')
    a=p.parse_args()
    if sys.platform!='win32':p.error('Se requiere Windows; PyInstaller no es un compilador cruzado.')
    if not a.revision_aprobada or not a.registro_revision.is_file():p.error('Revisión externa obligatoria. No ejecutar si existe una alerta activa.')
    if sys.maxsize<=2**32:p.error('Usa Python x64.')
    versions={n:md.version(n) for n in (*BUNDLE,'PyInstaller')}
    for n in ('tkinter','pyewf','PIL','cryptography','_cffi_backend'):
        if importlib.util.find_spec(n) is None:p.error('Falta '+n)
    subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-q'],cwd=ROOT,check=True)
    subprocess.run(command(),cwd=ROOT,check=True)
    exe=ROOT/'dist'/'AndroidForensicSuite'/'AndroidForensicSuite.exe'
    with tempfile.TemporaryDirectory() as td:
        report=Path(td)/'release.json'
        subprocess.run([str(exe),'--release-check',str(report),'--gui'],cwd=ROOT,check=True,timeout=120)
        data=json.loads(report.read_text(encoding='utf-8'))
        if data.get('estado')!='correcto' or not data.get('congelado') or data.get('pruebas',{}).get('GUI')!=24:raise RuntimeError('Prueba de EXE incorrecta')
        out={'estado':'candidato_no_publicar','versiones':versions,'prueba':data,'sha256_exe_sin_firmar':hashlib.sha256(exe.read_bytes()).hexdigest()}
        (ROOT/'dist'/'REVISION_COMPILACION.json').write_text(json.dumps(out,indent=2,ensure_ascii=False),encoding='utf-8')
    print('Candidato local. Falta firmar el EXE, compilar el Setup firmado y validar con Norton. No distribuir todavía.')

if __name__=='__main__': main()
