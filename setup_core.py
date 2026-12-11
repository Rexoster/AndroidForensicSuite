"""Local Windows setup helpers. No case data or phone access; no bundled third-party binaries."""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

VERSION = '0.41'
PACKAGES = {
    'sqlitecli': ('SQLite.SQLite', ('sqlite3.exe',)),
    'java': ('EclipseAdoptium.Temurin.21.JRE', ('java.exe',)),
    'adb': ('Google.PlatformTools', ('adb.exe',)),
    'photorec': ('CGSecurity.TestDisk', ('photorec_win.exe','photorec.exe')),
    'ffprobe': ('Gyan.FFmpeg', ('ffprobe.exe',)),
    'exiftool': ('OliverBetz.ExifTool', ('exiftool.exe',)),
}
MANUAL = {
    'tsk': ('The Sleuth Kit', 'https://www.sleuthkit.org/sleuthkit/download.php'),
    'aleapp': ('ALEAPP', 'https://github.com/abrignoni/ALEAPP'),
    'fqlite': ('FQLite', 'https://github.com/pawlaszczyk/fqlite/releases'),
    'pyewf': ('libewf / pyewf', 'https://github.com/libyal/libewf'),
}
FILES = ('dependency_remove.py','runtime_update.py','runtime_update_ui.py','release_identity.py','launcher.py','supervised_install.py','startup_checked.py','Arranque_Windows.bat','trust_review.py','SEGURIDAD.md','updater.py','update_ui.py','Actualizar.bat','sqlite_resume.py','ewf_resume.py','inventory_resume.py','windows_checks.py','usb_validation.py','Instalar_cifrado.bat','raw_resume.py','protected_backup.py','catalog_repair.py','acquisition_resume.py','project_tools.py','project_manager_ui.py','projects.py','project_ui.py','profiles.py','sqlite_lab.py','install_all.py','fixture_checks.py','release_check.py','Validar_Release_Windows.ps1','local_selftest.py','Autoprueba.bat','dependency_health.py','case_verify.py','f2fs_inventory.py','ext_scan.py','ext_recovery.py','mp4_prefix.py','sqlite_snapshot.py','Instalador_Windows.iss','Compilar_Setup.bat','fs_metadata.py','fragment_lab.py','case_stats.py','stats_view.py','frame_lab.py','thumbnail_grid.py','video_lab.py','multimedia.py','gallery.py','dependencies.py','theme.py','app.py','advanced.py','automatic.py','diagnostico.py','engine.py','evidence.py','ewf.py','formats.py','images.py','partitions.py','pipeline.py','recovery.py','sparse.py','sqlite_history.py','setup_core.py','setup_gui.py','README.md','Iniciar.bat','Probar.bat','Verificar_Windows.bat','Compilar_EXE.bat','Instalar.bat','LICENSES.md','RESULTADOS_PRUEBAS.txt')

def command(key):
    pkg=PACKAGES[key][0]
    # WinGet validates manifest hashes. Do not disable hash checking or accept agreements implicitly.
    return ['winget','install','--id',pkg,'--exact','--source','winget','--interactive']

def is_plain(p):
    try: return not p.is_symlink() and not (getattr(p.lstat(),'st_file_attributes',0)&0x400)
    except OSError: return False

def refresh_path():
    if sys.platform!='win32': return
    import winreg
    paths=[]
    for hive,key in ((winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),(winreg.HKEY_CURRENT_USER,'Environment')):
        try:
            with winreg.OpenKey(hive,key) as k: paths.append(os.path.expandvars(winreg.QueryValueEx(k,'Path')[0]))
        except OSError: pass
    os.environ['PATH']=os.pathsep.join([os.environ.get('PATH',''),*paths])

def locate(key,local=None,search_path=True):
    pkg,names=PACKAGES[key]
    if search_path:
        for name in names:
            found=shutil.which(name)
            if found and Path(found).is_file(): return str(Path(found).resolve())
    local=Path(local or os.environ.get('LOCALAPPDATA',Path.home()))
    base=local/'Microsoft'/'WinGet'/'Packages'
    if base.is_dir():
        for root in sorted(base.glob(pkg+'_*')):
            if not root.is_dir() or not is_plain(root): continue
            for folder,dirs,files in os.walk(root,followlinks=False):
                f=Path(folder); dirs[:]=[d for d in dirs if is_plain(f/d) and len((f/d).relative_to(root).parts)<=6]
                for name in names:
                    if name in files and is_plain(f/name): return str((f/name).resolve())
    return ''

def install_package(key,run=subprocess.run):
    result=run(command(key),check=False)
    refresh_path()
    path=locate(key)
    return {'codigo':result.returncode,'ruta':path,'estado':'localizado' if path else 'no_localizado'}

def config_path():
    if getattr(sys,'frozen',False):return Path(os.environ.get('LOCALAPPDATA',Path.home()))/'AndroidForensicSuite'/'motores.json'
    return Path(__file__).resolve().parent/'motores.json'

def load_config(path=None):
    try:
        data=json.loads(Path(path or config_path()).read_text(encoding='utf-8'))
        if not isinstance(data,dict): return {}
        result={}
        for key,value in data.items():
            if key not in (*PACKAGES,'tsk','aleapp','fqlite') or not isinstance(value,str): continue
            p=Path(value)
            if p.is_absolute() and (p.is_dir() if key=='tsk' else p.is_file()): result[key]=str(p)
        return result
    except (OSError,ValueError,TypeError): return {}

def save_config(path,config):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
        temp=Path(f.name); json.dump(config,f,ensure_ascii=False,indent=2)
    try: os.replace(temp,path)
    finally: temp.unlink(missing_ok=True)

def copy_app(source,dest):
    source=Path(source).resolve(); dest=Path(dest).resolve()
    if source==dest: return dest
    if source in dest.parents or dest in source.parents: raise ValueError('Origen y destino deben ser independientes.')
    # Versioned app directory; never copy cases or arbitrary user files.
    dest.mkdir(parents=True,exist_ok=True)
    for name in FILES:
        p=source/name
        if not p.is_file() or not is_plain(p): raise ValueError('Archivo de programa faltante: '+name)
        target=dest/name
        if target.exists() and not is_plain(target): raise ValueError('Destino no regular: '+name)
        shutil.copy2(p,target)
    for name in ('tests','demo'):
        if (source/name).is_dir(): shutil.copytree(source/name,dest/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    return dest

def desktop_shortcut(dest,run=subprocess.run):
    # Paths are passed as environment variables, not interpolated into executable PowerShell source.
    env=dict(os.environ,AFS_INSTALL_DIR=str(dest),AFS_PYTHON=str(Path(sys.executable).with_name('pythonw.exe')))
    code="""$ErrorActionPreference='Stop'; $w=New-Object -ComObject WScript.Shell; $d=[Environment]::GetFolderPath('DesktopDirectory'); $s=$w.CreateShortcut((Join-Path $d 'Android Forensic Suite.lnk')); $s.TargetPath=$env:AFS_PYTHON; $s.Arguments='"'+(Join-Path $env:AFS_INSTALL_DIR 'app.py')+'"'; $s.WorkingDirectory=$env:AFS_INSTALL_DIR; $s.Save()"""
    run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],env=env,check=True)


def register_reviewed_tool(key,path,*,approved=False,base=None):
    """Record an explicitly reviewed local installation, without executing it."""
    import trust_review as trust
    import dependencies as dep
    if not approved: raise ValueError('Revisión independiente requerida.')
    if key not in (*PACKAGES,'tsk','aleapp','fqlite'): raise ValueError('Componente no configurable.')
    path=Path(path)
    if not trust.plain_path(path): raise ValueError('Selecciona una ruta absoluta local sin enlaces.')
    candidate=dep.candidate(key,path)
    if not candidate or not trust.plain_path(Path(candidate)): raise ValueError('Ruta incompatible con el componente.')
    return dep.persist_config({key:candidate},base=base)


def reviewed_launch(root,interpreter,*,approved=False):
    """Prepare an explicit launch using the already-running reviewed Python interpreter."""
    import trust_review as trust
    if not approved: raise ValueError('Revisión independiente requerida.')
    root=Path(root); interpreter=Path(interpreter)
    if not trust.plain_path(root) or not trust.plain_path(interpreter) or not interpreter.is_file(): raise ValueError('Ruta local no válida.')
    if interpreter.resolve()!=Path(sys.executable).resolve(): raise ValueError('Usa el mismo intérprete revisado que inició el asistente.')
    script=root/'app.py'
    if not script.is_file() or not trust.plain_path(script): raise ValueError('Programa no encontrado o ruta no regular.')
    for name in FILES:
        f=root/name
        if not f.is_file() or not trust.plain_path(f): raise ValueError('Instalación incompleta o ruta no regular: '+name)
    return [str(interpreter),str(script)]
