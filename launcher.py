"""Stable launcher; verifies the active runtime before executing it."""
import os, sys, time, subprocess, tkinter as tk
from tkinter import messagebox
from pathlib import Path
import runtime_update as R
import release_identity as I

def main():
    root=Path(sys.executable).absolute().parent.parent
    if sys.argv[1:]==['--verify-only']:
        try:
            s=R.state(root);m=R.validate_runtime(R.runtime(root,s['active']),I.PUBLIC_KEY,I.REPOSITORY)
            return 0 if m['version']==s['active'] else 1
        except Exception:return 1
    dialog=tk.Tk();dialog.withdraw()
    try:
        if '--previous' in sys.argv[1:]:
            with R.updater.program_lock(root):
                if not messagebox.askyesno('Restaurar','Restaurar la versión anterior firmada. Puede contener vulnerabilidades corregidas.',parent=dialog):return
                R.rollback(root,I.PUBLIC_KEY,I.REPOSITORY)
            args=[]
        else:args=sys.argv[1:]
        for i in range(30):
            try:
                with R.updater.program_lock(root):
                    s=R.state(root); folder=R.runtime(root,s['active']);m=R.validate_runtime(folder,I.PUBLIC_KEY,I.REPOSITORY)
                    if m['version']!=s['active']:raise ValueError('Versión activa incorrecta')
                break
            except RuntimeError:
                if i==29:raise
                time.sleep(.3)
        subprocess.Popen([str(folder/R.EXE),*args],cwd=folder,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'})
    except Exception as exc:messagebox.showerror('AFS | Arranque seguro',str(exc),parent=dialog)
    finally:dialog.destroy()
if __name__=='__main__':raise SystemExit(main())
