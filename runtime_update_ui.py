"""In-app update UI. Network check is automatic; install/restart needs consent."""
import os, sys, threading, queue, subprocess, tkinter as tk
from tkinter import ttk,messagebox
import runtime_update as R
import release_identity as I

def automatic(app):
    root=R.layout()
    if root is None or not I.PUBLIC_KEY:return
    q=queue.Queue()
    def work():
        try:q.put(R.latest(I.REPOSITORY,I.PUBLIC_KEY))
        except Exception:q.put(None)
    threading.Thread(target=work,daemon=True).start()
    def poll():
        try:r=q.get_nowait()
        except queue.Empty:app.after(400,poll);return
        try:
            if r and R.version(r[1]['version'])>R.version(R.state(root)['highest']):
                app.append('Actualización firmada disponible: '+r[1]['version']+'. Abre Actualizaciones.\n')
                if R.auto_enabled(root):app.after(1000,lambda:prepare_when_idle(r))
        except Exception as e:app.append('Comprobación de actualización: '+str(e)+'\n')
    def prepare_when_idle(r):
        if not R.auto_enabled(root):return
        if getattr(app,'runtime_pending',None):return
        if app.busy or app.project is not None or app.grab_current() or getattr(app,'runtime_update_busy',False):
            app.after(5000,lambda:prepare_when_idle(r));return
        if R.version(r[1]['version'])<=R.version(R.state(root)['highest']):return
        app.runtime_update_busy=True
        def prepare():
            try:q.put(('done',R.prepare(root,r[0],I.PUBLIC_KEY,I.REPOSITORY)))
            except Exception as e:q.put(('error',str(e)))
        threading.Thread(target=prepare,daemon=True).start();app.after(400,finish)
    def finish():
        try:k,value=q.get_nowait()
        except queue.Empty:app.after(400,finish);return
        app.runtime_update_busy=False
        if k=='done':
            app.runtime_pending=value
            app.append('Actualización '+value+' verificada. Se activará al cerrar normalmente AFS si la descarga automática sigue habilitada.\n')
        else:app.append('Actualización automática no aplicada: '+value+'\n')
    app.after(400,poll)

def open_center(app):
    root=R.layout()
    if root is None or not I.PUBLIC_KEY:messagebox.showerror('Actualizaciones','Este EXE no tiene identidad de publicación configurada.',parent=app);return
    if getattr(app,'runtime_update_busy',False):messagebox.showinfo('Actualizaciones','Hay una preparación en curso.',parent=app);return
    win=tk.Toplevel(app);win.title('AFS | Actualizaciones firmadas');win.geometry('620x260');win.transient(app);win.grab_set()
    status=tk.StringVar(value='Buscando nueva versión…');ttk.Label(win,textvariable=status,wraplength=570,padding=20).pack(fill='x')
    auto=tk.BooleanVar(value=R.auto_enabled(root))
    ttk.Checkbutton(win,text='Descargar automáticamente al estar inactivo; activar al cerrar',variable=auto,command=lambda:R.set_auto(root,auto.get())).pack(pady=4)
    q=queue.Queue(); busy=[True]; result=[None]; action=[None]
    btn=ttk.Button(win,text='Descargar y verificar',state='disabled');btn.pack(pady=10)
    def run(fn):
        def work():
            try:q.put(('done',fn()))
            except Exception as e:q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def close():
        if not busy[0]:win.destroy()
    win.protocol('WM_DELETE_WINDOW',close)
    def download():
        if not app.can_switch() or app.busy:return
        busy[0]=True;app.runtime_update_busy=True;btn.configure(state='disabled');status.set('Preparando…');action[0]='prepare'
        run(lambda:R.prepare(root,result[0][0],I.PUBLIC_KEY,I.REPOSITORY,lambda s:q.put(('progress',s))))
    def restart(v):
        if not app.can_switch() or app.busy:return
        if not messagebox.askyesno('Reiniciar','La versión nueva está verificada. ¿Cerrar el proyecto y reiniciar AFS?',parent=win):return
        try:
            R.activate(root,v,I.PUBLIC_KEY,I.REPOSITORY)
            app.runtime_restart=root/'launcher'/'AFSLauncher.exe';win.destroy();app.close()
        except Exception as e:messagebox.showerror('Actualización',str(e),parent=win)
    def poll():
        try:k,data=q.get_nowait()
        except queue.Empty:win.after(150,poll);return
        if k=='progress':status.set(data)
        elif k=='error':busy[0]=False;app.runtime_update_busy=False;status.set('No se aplicó la actualización: '+data)
        elif action[0]=='prepare':busy[0]=False;app.runtime_update_busy=False;status.set('Versión '+data+' verificada y preparada.');btn.configure(text='Activar y reiniciar',state='normal',command=lambda:restart(data))
        else:
            busy[0]=False;result[0]=data;v=data[1]['version']
            if R.version(v)>R.version(R.state(root)['highest']):status.set('Versión firmada disponible: '+v);btn.configure(state='normal',command=download)
            else:status.set('No hay una versión posterior disponible.')
        win.after(150,poll)
    run(lambda:R.latest(I.REPOSITORY,I.PUBLIC_KEY));win.after(150,poll)
