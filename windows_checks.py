"""Read-only Windows diagnostics. No registry writes, device writes, or automatic mounting."""
import os, sys, ctypes, subprocess, json, shutil
from pathlib import Path

def _windows():
    if sys.platform!='win32':raise OSError('Esta comprobación requiere Windows físico o virtual.')

def association_query():
    _windows()
    from ctypes import wintypes
    f=ctypes.windll.shlwapi.AssocQueryStringW
    f.argtypes=[wintypes.DWORD,wintypes.DWORD,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)];f.restype=ctypes.c_long
    n=wintypes.DWORD(0);f(0,1,'.afsproj','open',None,ctypes.byref(n))
    if not 0<n.value<=32768:return ''
    buf=ctypes.create_unicode_buffer(n.value)
    if f(0,1,'.afsproj','open',buf,ctypes.byref(n))!=0:return ''
    return buf.value

def association_report(command=None, expected=None):
    if command is None:command=association_query()
    if expected is None and getattr(sys,'frozen',False):
        import runtime_update
        root=runtime_update.layout()
        expected=str(root/'launcher'/'AFSLauncher.exe') if root else sys.executable
    # Strictly compare the quoted executable and single quoted argument. Never execute a registry command.
    import re, ntpath
    m=re.fullmatch(r'\s*"([^"\r\n]+)"\s+"%1"\s*',command or '',re.I)
    norm=lambda x:ntpath.normcase(ntpath.normpath(x))
    match=bool(expected and m and norm(m.group(1))==norm(str(expected)))
    return {'estado':'coincide' if match else 'sin_verificar' if not expected else 'no_coincide','comando_efectivo':command,'ejecutable_esperado':str(expected or ''),'alcance':'Consulta efectiva de asociación. No abre ni modifica el registro. El doble clic debe probarse en Windows.'}

def powershell_json(script):
    _windows();exe=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    if not exe.is_file():raise OSError('PowerShell de Windows no disponible.')
    p=subprocess.run([str(exe),'-NoLogo','-NoProfile','-NonInteractive','-Command',"[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; $ErrorActionPreference='Stop'; "+script],capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:raise OSError(p.stderr.decode('utf-8','replace')[:500] or 'Consulta de Windows fallida.')
    return json.loads(p.stdout.decode('utf-8-sig'))

def portable_devices():
    """Enumerate WPD class only. Presence does not demonstrate MTP file access."""
    data=powershell_json("$d=@(Get-PnpDevice -PresentOnly -Class WPD | Select-Object FriendlyName,Status,InstanceId); ConvertTo-Json -InputObject $d -Compress")
    if not isinstance(data,list):raise ValueError('Respuesta WPD inesperada.')
    return {'dispositivos_wpd':data,'estado':'detectados' if data else 'ninguno','alcance':'Solo detección WPD. No demuestra protocolo MTP ni acceso a archivos. Para importar, copia manualmente los archivos autorizados a una carpeta local y usa Carpeta / respaldo.'}

def volume_report(path):
    """Check whether the existing local drive is protected by BitLocker, without changing it."""
    _windows();drive=Path(path).resolve().drive
    import re
    if not re.fullmatch(r'[A-Za-z]:',drive):raise ValueError('Selecciona una unidad local; no se certifica cifrado de red.')
    data=powershell_json("$v=Get-BitLockerVolume -MountPoint '"+drive+"'; $v | Select-Object MountPoint,@{N='VolumeStatus';E={$_.VolumeStatus.ToString()}},@{N='ProtectionStatus';E={$_.ProtectionStatus.ToString()}},EncryptionPercentage | ConvertTo-Json -Compress")
    ok=data.get('VolumeStatus')=='FullyEncrypted' and data.get('ProtectionStatus')=='On' and data.get('EncryptionPercentage')==100
    return {'estado':'volumen_protegido' if ok else 'proteccion_no_confirmada','unidad':data,'alcance':'Protección de volumen en reposo, no contraseña propia de AFS ni protección frente a procesos de la sesión desbloqueada. No certifica temporales, cachés o destinos fuera de esta unidad.'}
