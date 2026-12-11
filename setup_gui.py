"""Passive inventory and explicitly authorized interactive setup."""
import json, sys, threading, queue, webbrowser, subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import setup_core as core
import trust_review as trust
import dependencies as dep
import theme
import supervised_install as installer
import dependency_remove as removal
import updater
import runtime_update

class Setup(tk.Tk):
    def __init__(self):
        super().__init__(); theme.apply(self); self.title('AFS | Centro de instalación 0.41 - instalación supervisada'); self.geometry('1040x660'); self.minsize(820,540)
        self.config=dep.effective_config(); self.install_dir=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent; self.reviews=[]; self.results={}; self.q=queue.Queue(); self.busy=False
        pane=ttk.Frame(self,padding=20);pane.pack(fill='both',expand=True)
        ttk.Label(pane,text='Centro de confianza e instalación',style='Title.TLabel').pack(anchor='w')
        ttk.Label(pane,text='Detección pasiva al abrir. Instala dependencias faltantes únicamente tras autorización. Conserva Norton activo; detén la instalación ante cualquier alerta.',wraplength=850).pack(anchor='w',pady=(5,15))
        self.table=ttk.Treeview(pane,columns=('name','state','path'),show='headings',selectmode='browse');self.table.pack(fill='both',expand=True)
        for col,label,w in [('name','Componente',235),('state','Estado',170),('path','Ubicación / versión declarada',490)]:self.table.heading(col,text=label);self.table.column(col,width=w)
        b=ttk.Frame(pane);b.pack(fill='x',pady=12)
        for title,fn in [('Detectar existentes',self.detect),('Fuente oficial',self.source),('Comparar SHA-256',self.check_file),('Guardar informe',self.report)]:ttk.Button(b,text=title,command=fn).pack(side='left',padx=(0,6))
        self.status=tk.StringVar(value='Sin escaneo.');ttk.Label(pane,textvariable=self.status,wraplength=900).pack(anchor='w')
        actions=ttk.Frame(pane);actions.pack(fill='x',pady=(10,0))
        ttk.Button(actions,text='Instalar todas las faltantes',style='Accent.TButton',command=lambda:self.install_missing()).pack(side='left',padx=(0,6))
        ttk.Button(actions,text='Instalar seleccionada',command=self.install_selected).pack(side='left',padx=(0,6))
        ttk.Button(actions,text='Configurar motor revisado',command=self.configure_tool).pack(side='left')
        ttk.Button(actions,text='Instalar copia local',command=self.copy_program).pack(side='right',padx=(6,0))
        ttk.Button(actions,text='Abrir programa',style='Accent.TButton',command=self.open_program).pack(side='right')
        removebar=ttk.Frame(pane);removebar.pack(fill='x',pady=(8,0))
        ttk.Button(removebar,text='Desinstalar seleccionada',command=self.remove_selected).pack(side='left',padx=(0,6))
        ttk.Button(removebar,text='Desinstalar propias',command=self.remove_all).pack(side='left',padx=(0,6))
        ttk.Button(removebar,text='Aplicaciones de Windows',command=self.windows_apps).pack(side='left')
        self.destination=tk.StringVar(value=str(self.install_dir));ttk.Label(pane,textvariable=self.destination,wraplength=900).pack(anchor='w',pady=(8,0))
        self.after(100,self.poll);self.after_idle(self.detect);self.protocol('WM_DELETE_WINDOW',self.close_setup)
    def windows_apps(self):
        if self.busy:return
        if sys.platform=='win32':
            import os
            os.startfile('ms-settings:appsfeatures')
    def remove_selected(self):
        k=self.selected()
        if k:self.remove_keys([k])
    def remove_all(self):
        self.remove_keys(list(reversed(installer.ORDER)))
    def remove_keys(self,keys):
        if self.busy:return
        base=dep.base_dir()
        try: keys=[k for k in keys if removal.eligible(base,k)]
        except Exception as exc:messagebox.showerror('Propiedad',str(exc),parent=self);return
        if not keys:
            messagebox.showinfo('Desinstalación','No hay propiedad comprobada. Las instalaciones anteriores a este registro y los módulos Python se protegen. Puedes revisarlas en Aplicaciones de Windows.',parent=self);return
        if not messagebox.askyesno('Desinstalar dependencias','Cierra la ventana principal de AFS y cualquier otro programa que utilice estas herramientas. Pueden ser compartidas con otros programas. Confirma que no las necesitan y autoriza retirar:\n'+ '\n'.join(trust.SOURCES[k][0] for k in keys),parent=self):return
        self.busy=True;self.status.set('Desinstalación supervisada…')
        def work():
            try:
                root=runtime_update.layout() if getattr(sys,'frozen',False) else self.install_dir
                with updater.program_lock(root or self.install_dir):
                    for k in keys:
                        self.q.put(('progress',removal.remove(base,k,approved=True)))
                self.q.put(('removed',))
            except Exception as exc:self.q.put(('remove_error',str(exc)))
        threading.Thread(target=work,daemon=True).start()
    def close_setup(self):
        if self.busy:messagebox.showinfo('Operación activa','Finaliza el instalador externo o espera a que termine la operación.',parent=self);return
        self.destroy()
    def install_selected(self):
        k=self.selected()
        if k=='python':messagebox.showinfo('Python','El EXE incorpora su entorno Python. En modo fuente utiliza el Python instalado.',parent=self);return
        if k:self.install_missing([k])
    def install_missing(self,keys=None):
        if self.busy:return
        if sys.platform!='win32':messagebox.showinfo('Windows','El instalador integral está destinado a Windows.',parent=self);return
        keys=list(keys or installer.ORDER)
        names='\n'.join(trust.SOURCES[k][0] for k in keys)
        if not messagebox.askyesno('Instalación supervisada','Cierra la ventana principal de AFS antes de instalar. Se conservarán los componentes localizados sin ejecutarlos. Los faltantes se instalarán desde WinGet, GitHub o PyPI, según corresponda. WinGet puede pedir confirmaciones adicionales. No continúes si Norton mantiene una alerta o la revisión independiente está pendiente.\n\n'+names+'\n\n¿Confirmas la revisión de seguridad y autorizas la instalación?',parent=self):return
        self.busy=True;self.status.set('Instalación supervisada en curso. Consulta también la consola.')
        def work():
            try:
                def log(msg):
                    self.q.put(('progress',msg))
                root=runtime_update.layout() if getattr(sys,'frozen',False) else self.install_dir
                with updater.program_lock(root or self.install_dir):
                    config,report=installer.execute(keys,self.config,dep.base_dir(),log,approved=True)
                self.q.put(('installed',config,report))
            except Exception as exc:self.q.put(exc)
        threading.Thread(target=work,daemon=True).start()
    def selected(self):
        s=self.table.selection()
        if not s:messagebox.showinfo('Seleccionar','Selecciona un componente.',parent=self);return None
        return s[0]
    def detect(self):
        if self.busy:return
        self.busy=True;self.status.set('Buscando rutas y metadatos, sin ejecutar programas…')
        def work():
            try:self.q.put(trust.inventory(self.config))
            except Exception as exc:self.q.put(exc)
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:r=self.q.get_nowait()
        except queue.Empty:r=None
        if isinstance(r,tuple) and r[0]=='progress':
            self.status.set(r[1]);self.after(100,self.poll);return
        if isinstance(r,tuple) and r[0] in ('removed','remove_error'):
            self.busy=False
            if r[0]=='remove_error':messagebox.showerror('Desinstalación interrumpida',r[1],parent=self)
            else:messagebox.showinfo('Desinstalación','Operación confirmada.',parent=self)
            self.config=dep.effective_config();self.detect();self.after(100,self.poll);return
        if isinstance(r,tuple) and r[0]=='installed':
            _,self.config,report=r;self.busy=False
            self.status.set('Informe: '+str(dep.base_dir()/'ultima_instalacion.json'))
            summary='\n'.join(k+': '+v['estado']+(' - '+v.get('error','') if v.get('error') else '') for k,v in report['intentos'].items())
            messagebox.showinfo('Resultado de instalación',summary+'\n\nReinicia el asistente si los módulos nuevos aún no aparecen. Localización no equivale a validación.',parent=self)
            self.detect();self.after(100,self.poll);return
        if r is not None:
            self.busy=False
            if isinstance(r,Exception):self.status.set(str(r))
            else:
                self.results=r; self.table.delete(*self.table.get_children())
                for k,v in r.items():
                    try: owned=removal.eligible(dep.base_dir(),k)
                    except Exception: owned=False
                    self.table.insert('','end',iid=k,values=(trust.SOURCES[k][0],v['estado']+(' | propia' if owned else ' | protegida'),v['ruta']))
                self.status.set('Inventario terminado. Localizado no significa auténtico ni verificado.')
        self.after(100,self.poll)
    def source(self):
        k=self.selected()
        if k and messagebox.askyesno('Fuente oficial','Abrir en tu navegador:\n'+trust.SOURCES[k][1]+'\nNo se descarga ni instala automáticamente.',parent=self):webbrowser.open(trust.SOURCES[k][1])
    def check_file(self):
        k=self.selected()
        if not k:return
        path=filedialog.askopenfilename(parent=self,title='Selecciona el archivo descargado del proveedor')
        if not path:return
        version=simpledialog.askstring('Versión','Versión exacta publicada:',parent=self)
        if not version:return
        expected=simpledialog.askstring('SHA-256','Pega el SHA-256 publicado por el proveedor, obtenido de forma independiente:',parent=self)
        if not expected:return
        try:
            r=trust.review(k,path,version,expected);self.reviews.append(r);self.status.set(k+': '+r['estado']+'; firma y antivirus no comprobados.');messagebox.showinfo('Integridad',self.status.get(),parent=self)
        except Exception as exc:messagebox.showerror('Verificación',str(exc),parent=self)
    def report(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='confianza_dependencias.json')
        if path:
            try:core.save_config(path,{'inventario':self.results,'revisiones':self.reviews,'ejecucion_automatica':False})
            except Exception as exc:messagebox.showerror('Informe',str(exc),parent=self)
    def copy_program(self):
        if self.busy:return
        if getattr(sys,'frozen',False):
            messagebox.showinfo('Instalación','El instalador de Windows gestiona la copia del EXE.',parent=self);return
        if not messagebox.askyesno('Copia local','Solo copia archivos de AFS; no instala ni ejecuta terceros, ni crea accesos directos. No continúes si Norton mantiene el bloqueo o la revisión de seguridad está pendiente. ¿La revisión independiente ya autorizó esta versión?',parent=self):return
        path=filedialog.askdirectory(parent=self,title='Selecciona una carpeta vacía para el programa')
        if not path:return
        try:
            dest=Path(path)
            if any(dest.iterdir()):raise ValueError('La carpeta debe estar vacía. Para conservar una instalación existente usa el centro de actualizaciones tras su revisión de seguridad.')
            core.copy_app(Path(__file__).resolve().parent,dest);self.install_dir=dest.resolve();self.destination.set(str(self.install_dir));self.status.set('Instalación local completada; no se ejecutó el programa.')
        except Exception as exc:messagebox.showerror('Copia',str(exc),parent=self)
    def configure_tool(self):
        if self.busy:return
        k=self.selected()
        if not k:return
        if k not in (*core.PACKAGES,'tsk','aleapp','fqlite'):
            messagebox.showinfo('Dependencia','Instala este componente por el procedimiento oficial, después de revisar su procedencia y seguridad. Para módulos Python se utiliza el mismo intérprete que AFS.',parent=self);return
        path=(filedialog.askdirectory(parent=self,title='Carpeta de herramientas de Sleuth Kit') if k=='tsk' else filedialog.askopenfilename(parent=self,title='Selecciona el ejecutable o archivo ya instalado y revisado'))
        if not path:return
        if not messagebox.askyesno('Configurar dependencia','Solo registra una instalación previamente revisada y autorizada. No se ejecutará el archivo. No selecciones herramientas bloqueadas por Norton. ¿Confirmas que has comprobado su procedencia y seguridad?',parent=self):return
        try:
            self.config=core.register_reviewed_tool(k,path,approved=True)
            self.detect()
        except Exception as exc:messagebox.showerror('Configuración',str(exc),parent=self)
    def open_program(self):
        if self.busy:return
        if not messagebox.askyesno('Abrir AFS','Solo abre el programa si Norton y la revisión independiente han autorizado esta versión. No continúes si hay alertas o una revisión pendiente. ¿Confirmas la autorización de seguridad?',parent=self):return
        try:
            if getattr(sys,'frozen',False):
                process=subprocess.Popen([sys.executable],cwd=str(self.install_dir))
            else:
                args=core.reviewed_launch(self.install_dir,sys.executable,approved=True)
                process=subprocess.Popen([args[0],str(self.install_dir/'startup_checked.py'),'app'],cwd=str(self.install_dir))
            self.status.set('Arranque solicitado; los errores se guardan en AFS-Logs.')
            self.after(1500,lambda:self.check_launch(process))
        except Exception as exc:messagebox.showerror('Abrir programa',str(exc),parent=self)
    def check_launch(self,process):
        code=process.poll()
        if code is not None and code!=0:
            messagebox.showerror('Error de arranque',f'AFS terminó con código {code}. Revisa la consola y los registros AFS-Logs en AppData\\Local.',parent=self)
        elif code is None:
            self.after(1500,lambda:self.check_launch(process))
if __name__=='__main__':Setup().mainloop()
