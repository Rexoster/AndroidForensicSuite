"""Standalone updater. Run outside the installed app directory when updating it."""
import argparse, os, queue, subprocess, sys, threading, tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
import updater


def detect_target():
    base=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'AndroidForensicSuite'
    found=[]
    for folder in base.glob('v*'):
        try: found.append((updater.version(updater.installed_version(folder)),folder))
        except (OSError,ValueError): pass
    return str(max(found,default=(None,''),key=lambda x:x[0])[1])


class Window(tk.Tk):
    def __init__(self,args):
        super().__init__();self.title('AFS | Actualizaciones');self.geometry('820x560');self.minsize(720,520)
        self.configure(bg='#101923');s=ttk.Style(self);s.theme_use('clam');s.configure('.',background='#101923',foreground='#e5edf5',font=('Segoe UI',10));s.configure('TEntry',fieldbackground='#243548',foreground='#ffffff',insertcolor='white');s.configure('TButton',background='#25374b',padding=9);s.map('TButton',background=[('active','#355875')]);s.configure('Accent.TButton',background='#147c85',foreground='white');s.configure('Title.TLabel',font=('Segoe UI',23,'bold'));s.configure('Hint.TLabel',foreground='#a7bccd');s.configure('TProgressbar',background='#39c3b1',troughcolor='#243548')
        self.target=tk.StringVar(value=args.target or detect_target());near=sorted(Path(__file__).parent.glob('*.afsupdate'));self.package=tk.StringVar(value=args.package or (str(near[-1]) if near else ''));self.expected=tk.StringVar();self.status=tk.StringVar(value='Selecciona el paquete y un SHA-256 obtenido de un canal independiente confiable.');self.busy=False;self.q=queue.Queue()
        f=ttk.Frame(self,padding=24);f.pack(fill='both',expand=True);f.columnconfigure(0,weight=1)
        ttk.Label(f,text='Centro de actualizaciones',style='Title.TLabel').grid(row=0,column=0,columnspan=2,sticky='w');ttk.Label(f,text='Conserva tus proyectos, configuraciones y herramientas instaladas.',style='Hint.TLabel').grid(row=1,column=0,columnspan=2,sticky='w',pady=(4,22))
        for r,label,var,choose in [(2,'Carpeta actual de Android Forensic Suite',self.target,self.choose_target),(4,'Paquete descargado (.afsupdate)',self.package,self.choose_package)]:
            ttk.Label(f,text=label).grid(row=r,column=0,columnspan=2,sticky='w');ttk.Entry(f,textvariable=var).grid(row=r+1,column=0,sticky='ew',pady=(4,14));ttk.Button(f,text='Examinar',command=choose).grid(row=r+1,column=1,padx=(8,0),pady=(4,14))
        ttk.Label(f,text='SHA-256 independiente del paquete (no el del manifiesto interno)').grid(row=6,column=0,columnspan=2,sticky='w');ttk.Entry(f,textvariable=self.expected).grid(row=7,column=0,columnspan=2,sticky='ew',pady=(4,14));self.progress=ttk.Progressbar(f,mode='indeterminate');self.progress.grid(row=8,column=0,columnspan=2,sticky='ew',pady=(4,10));ttk.Label(f,textvariable=self.status,wraplength=650,style='Hint.TLabel').grid(row=9,column=0,columnspan=2,sticky='w')
        b=ttk.Frame(f);b.grid(row=10,column=0,columnspan=2,sticky='ew',pady=(18,0));self.apply_btn=ttk.Button(b,text='Actualizar ahora',style='Accent.TButton',command=self.start);self.apply_btn.pack(side='left');self.restore_btn=ttk.Button(b,text='Restaurar versión anterior',command=self.restore);self.restore_btn.pack(side='left',padx=8);self.open_btn=ttk.Button(b,text='Abrir programa',command=self.open_app);self.open_btn.pack(side='right');self.protocol('WM_DELETE_WINDOW',self.close);self.after(100,self.poll)
    def choose_target(self):
        p=filedialog.askdirectory(parent=self,title='Carpeta que contiene app.py');
        if p:self.target.set(p)
    def choose_package(self):
        p=filedialog.askopenfilename(parent=self,filetypes=[('Actualización AFS','*.afsupdate')]);
        if p:self.package.set(p)
    def start(self):
        if self.busy:return
        try:
            if not self.target.get().strip() or not self.package.get().strip():raise ValueError('Selecciona la instalación y el paquete.')
            root=Path(self.target.get()).resolve();package=Path(self.package.get()).absolute();old=updater.installed_version(root);expected=self.expected.get().strip().lower()
            import re
            if not re.fullmatch('[a-f0-9]{64}',expected):raise ValueError('Indica un SHA-256 independiente válido.')
            if Path(__file__).resolve().parent==root:raise ValueError('Para actualizar, abre el centro desde el menú de AFS o desde el ZIP nuevo descomprimido en otra carpeta.')
            if not messagebox.askyesno('Confirmar actualización',f'Versión instalada: {old}\n\nNo continúes si Norton bloqueó el paquete o la revisión independiente sigue pendiente. Cierra AFS. El actualizador verificará el SHA-256 completo antes de ejecutar la autoprueba. El hash no sustituye una firma digital. ¿Confirmas la aprobación independiente de seguridad y procedencia?' ,parent=self):return
            self.work(lambda:updater.apply_reviewed(root,package,expected,progress=lambda text:self.q.put(('progress',text))))
        except Exception as e:messagebox.showerror('Actualización',str(e),parent=self)
    def restore(self):
        if self.busy:return
        try:
            if not self.target.get().strip():raise ValueError('Selecciona la instalación.')
            root=Path(self.target.get()).resolve()
            if Path(__file__).resolve().parent==root:raise ValueError('Abre el actualizador desde otra carpeta o desde el menú de AFS.')
            if not messagebox.askyesno('Restaurar','Solo restaura un respaldo que haya sido revisado y autorizado. No restaures una versión bloqueada por Norton. Cierra todas las instancias de AFS. Los proyectos no se modificarán.',parent=self):return
            self.work(lambda:updater.rollback(root))
        except Exception as e:messagebox.showerror('Restaurar',str(e),parent=self)
    def work(self,fn):
        self.busy=True;self.status.set('Preparando…');self.progress.start(12)
        for b in (self.apply_btn,self.restore_btn,self.open_btn):b.configure(state='disabled')
        def worker():
            try:self.q.put(('done',fn()))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,val=self.q.get_nowait()
                if kind=='progress':self.status.set(val);continue
                self.progress.stop();self.busy=False
                for b in (self.apply_btn,self.restore_btn,self.open_btn):b.configure(state='normal')
                if kind=='done':self.status.set('Versión disponible: '+(val['new'] if val['state']=='committed' else val['old'])+'. Los datos existentes se conservaron.');messagebox.showinfo('AFS',self.status.get(),parent=self)
                else:self.status.set('No se completó la operación. Revisa el mensaje; si se interrumpió, usa Restaurar.');messagebox.showerror('AFS',val,parent=self)
        except queue.Empty:pass
        self.after(100,self.poll)
    def open_app(self):
        if self.busy:return
        try:
            if not self.target.get().strip():raise ValueError('Selecciona la instalación.')
            root=Path(self.target.get()).resolve();updater.installed_version(root)
            if updater.pending(root):raise RuntimeError('Actualización interrumpida. Restaura primero.')
            subprocess.Popen([sys.executable,str(root/'app.py')],cwd=root);self.destroy()
        except Exception as e:messagebox.showerror('AFS',str(e),parent=self)
    def close(self):
        if not self.busy:self.destroy()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--target');p.add_argument('--package');Window(p.parse_args()).mainloop()
