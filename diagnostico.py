"""Check local desktop prerequisites without opening device data or installing tools."""
import sys, platform, shutil

def main():
    from engine import VERSION
    print(f'Android Forensic Suite {VERSION} | Diagnostico local')
    print('Sistema:',platform.platform()); print('Python:',sys.version.split()[0]); ok=sys.version_info>=(3,10)
    if not ok: print('ERROR: Python 3.10 o superior requerido.')
    try:
        import tkinter as tk
        root=tk.Tk(); root.withdraw(); print('Tcl/Tk:',root.tk.call('info','patchlevel')); root.destroy()
    except Exception as e: print('ERROR Tcl/Tk o pantalla:',e); ok=False
    import trust_review, dependencies
    for key,result in trust_review.inventory(dependencies.effective_config()).items():
        print(key+':',result['ruta'] or 'No localizado', '('+result['estado']+')')
    print('No se leyeron datos del telefono.','Requisitos base correctos.' if ok else 'Faltan requisitos base.')
    return 0 if ok else 1
if __name__=='__main__': sys.exit(main())
