"""Compact project control center; all backup I/O is off the UI thread."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from pathlib import Path
import threading,queue
import project_tools as T, theme, protected_backup as S, catalog_repair as R, windows_checks as W
import json

class Manager(tk.Toplevel):
    def __init__(self,app):
        super().__init__(app);self.app=app;self.title('AFS | Centro de proyectos');self.geometry('850x610');self.minsize(740,480);self.transient(app);self.grab_set();self.job=False;self.cancel=threading.Event();self.q=queue.Queue();self.protocol('WM_DELETE_WINDOW',self.close)
        f=ttk.Frame(self,padding=22);f.pack(fill='both',expand=True);ttk.Label(f,text='ESPACIO DE TRABAJO',style='Kicker.TLabel').pack(anchor='w');ttk.Label(f,text='Gestionar proyectos',style='Title.TLabel').pack(anchor='w',pady=(4,8));self.summary=ttk.Label(f,style='Sub.TLabel',wraplength=720);self.summary.pack(anchor='w',pady=(0,14));
        buttons=ttk.Frame(f);buttons.pack(fill='x',pady=(0,12));self.buttons=[]
        for label,fn in [('Nuevo',app.new_project),('Abrir .afsproj',app.load_project)]:
            b=ttk.Button(buttons,text=label,command=lambda fn=fn:(self.close(),fn()));b.pack(side='left',padx=(0,6));self.buttons.append(b)
        for label,fn in [('Crear respaldo',self.backup),('Importar respaldo',self.restore)]:
            b=ttk.Button(buttons,text=label,command=fn);b.pack(side='left',padx=(0,6));self.buttons.append(b)
        utilities=ttk.Frame(f);utilities.pack(fill='x',pady=(0,10));
        for label,fn in [('Espacio utilizado',self.storage),('Limpiar temporales',self.clean),('Reparar catálogo',self.repair),('Cerrar proyecto',self.close_project)]:
            b=ttk.Button(utilities,text=label,command=fn);b.pack(side='left',padx=(0,6));self.buttons.append(b)
        diagnostics=ttk.Frame(f);diagnostics.pack(fill='x',pady=(0,10))
        for label,fn in [('Asociación .afsproj',self.association),('Protección del disco',self.volume),('Detectar WPD / MTP',self.portable)]:
            b=ttk.Button(diagnostics,text=label,command=fn);b.pack(side='left',padx=(0,6));self.buttons.append(b)
        footer=ttk.Frame(f);footer.pack(side='bottom',fill='x',pady=(12,0));self.status=tk.StringVar(value='Listo');ttk.Label(footer,textvariable=self.status,style='Sub.TLabel',wraplength=570).pack(side='left',fill='x',expand=True);self.stop=ttk.Button(footer,text='Cancelar tarea',command=self.cancel.set,state='disabled');self.stop.pack(side='right')
        tabs=ttk.Notebook(f);tabs.pack(fill='both',expand=True);r=ttk.Frame(tabs,padding=8);h=ttk.Frame(tabs,padding=8);tabs.add(r,text='Recientes');tabs.add(h,text='Operaciones del proyecto')
        self.rec=ttk.Treeview(r,columns=('name','path'),show='headings',selectmode='browse');self.rec.heading('name',text='Proyecto');self.rec.heading('path',text='Ubicación');self.rec.column('name',width=180);self.rec.column('path',width=420);ttk.Button(r,text='Abrir seleccionado',command=self.open_recent).pack(side='bottom',anchor='e',pady=(8,0));self.rec.pack(fill='both',expand=True);self.rec.bind('<Double-1>',lambda _:self.open_recent())
        self.history=ttk.Treeview(h,columns=('time','profile','state'),show='headings',selectmode='browse');self.history.heading('time',text='Fecha UTC');self.history.heading('profile',text='Operación');self.history.heading('state',text='Estado');self.history.column('time',width=210);self.history.column('profile',width=150);self.history.column('state',width=140);ttk.Button(h,text='Reanudar operación seleccionada',style='Accent.TButton',command=self.resume).pack(side='bottom',anchor='e',pady=(8,0));self.history.pack(fill='both',expand=True);
        self.refresh();self.after(120,self.poll)
    def refresh(self):
        p=self.app.project;self.summary.configure(text=(p.info['name']+'  |  '+str(p.root)) if p else 'Ningún proyecto abierto. Crea uno o selecciona un proyecto reciente.');self.recs=T.recent();self.rec.delete(*self.rec.get_children());self.history.delete(*self.history.get_children())
        for i,r in enumerate(self.recs):self.rec.insert('','end',iid=str(i),values=(r['name'],r['path']))
        self.runs={r['id']:r for r in p.runs()} if p else {}
        for r in self.runs.values():self.history.insert('','end',iid=r['id'],values=(r['started'][:19],r['profile'] or r['mode'],r['state']))
    def close(self):
        if self.job:self.cancel.set();return
        self.destroy()
    def open_recent(self):
        if self.job:return
        sel=self.rec.selection()
        if sel:path=self.recs[int(sel[0])]['path'];self.close();self.app.load_project(path)
    def resume(self):
        if self.job:return
        sel=self.history.selection()
        if not sel:return
        r=self.runs[sel[0]]
        checkpoint={'sqlitelab':('sqlite_checkpoint','progreso.json'),'ewf':('ewf_checkpoint','progreso.json'),'extscan':('inventory_checkpoint','progreso.sqlite'),'f2fsscan':('inventory_checkpoint','progreso.sqlite')}.get(r['mode'],('raw_checkpoint','progreso.sqlite'))
        if r['mode'] in ('raw','split','profiles','ewf','extscan','f2fsscan','sqlitelab') and (r['state'] in ('interrumpido','cancelado','error') or (r['mode']=='sqlitelab' and r['state']=='parcial')) and (self.app.project.work/'operaciones'/__import__('projects').safe_name(r['profile'] or r['mode'])/r['id']).joinpath(*checkpoint).is_file():
            self.close();self.app.prepare_scan_resume(r);return
        if r['mode']!='usbresume' or r['state'] not in ('interrumpido','cancelado','parcial','error'):
            messagebox.showinfo('Reanudar','Selecciona una adquisición reanudable incompleta.',parent=self);return
        self.close();self.app.prepare_resume(r)
    def task(self,fn,action):
        if self.job:return
        self.job=True;self.app.busy=True;self.cancel.clear();self.status.set('Trabajando: '+action);self.stop.configure(state='normal')
        for b in self.buttons:b.configure(state='disabled')
        def work():
            try:self.q.put((action,fn()))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def backup(self):
        if self.job:return
        if not self.app.project:messagebox.showinfo('Respaldo','Abre un proyecto.',parent=self);return
        p=self.app.project
        secure=messagebox.askyesnocancel('Protección del respaldo','¿Cifrar el respaldo con contraseña? El proyecto activo y los temporales no se cifran. No: respaldo normal.',parent=self)
        if secure is None:return
        ext=S.EXT if secure else T.BACKUP_EXT
        path=filedialog.asksaveasfilename(parent=self,defaultextension=ext,filetypes=[('Respaldo AFS','*'+ext)],initialfile=p.file.stem+ext)
        if not path:return
        if secure:
            pw=simpledialog.askstring('Contraseña','Contraseña del respaldo (mínimo 12 caracteres)',show='*',parent=self)
            if pw is None:return
            if len(pw)<12:messagebox.showerror('Contraseña','Usa al menos 12 caracteres.',parent=self);return
            if pw!=simpledialog.askstring('Confirmar','Repite la contraseña',show='*',parent=self):messagebox.showerror('Contraseña','No coincide.',parent=self);return
            self.task(lambda:S.backup(p,path,pw,self.cancel),'respaldo')
        else:self.task(lambda:T.backup(p,path,self.cancel),'respaldo')
    def restore(self):
        if self.job:return
        path=filedialog.askopenfilename(parent=self,filetypes=[('Respaldo AFS','*.afsbackup *.afssecure')]);parent=filedialog.askdirectory(parent=self,title='Destino del proyecto restaurado') if path else ''
        if not parent:return
        if Path(path).suffix.lower()==S.EXT:
            pw=simpledialog.askstring('Contraseña','Contraseña del respaldo',show='*',parent=self)
            if pw is not None:self.task(lambda:S.restore(path,parent,pw,self.cancel),'restaurar')
        else:self.task(lambda:T.restore(path,parent,self.cancel),'restaurar')
    def close_project(self):
        if self.job or not self.app.project:return
        if not self.app.can_switch():return
        if self.app.project_browser and self.app.project_browser.winfo_exists():self.app.project_browser.close()
        self.app.project.close();self.app.project=None;self.app.resume_run_id=None;self.app.last=None;self.app.project_label.configure(text='Sin proyecto activo');self.app.case_metric.set('Ninguno');self.app.openb.configure(state='disabled');self.app.authorized.set(False);self.refresh()
    def repair(self):
        if self.job:return
        path=filedialog.askopenfilename(parent=self,filetypes=[('Proyecto AFS','*.afsproj')],title='Proyecto cerrado con catálogo dañado')
        if not path:return
        if self.app.project and Path(path).resolve()==self.app.project.file.resolve():messagebox.showwarning('Reparación','Cierra el proyecto antes de reparar.',parent=self);return
        choice=messagebox.askyesnocancel('Reparar catálogo','Sí: restaurar respaldo válido. No: reconstruir desde manifiestos sin respaldo (hallazgos bloqueados para exportación; historial perdido). Cancelar: no cambiar nada.',parent=self)
        if choice is not None:self.task(lambda:R.restore_snapshot(path,self.cancel) if choice else R.rebuild_from_manifests(path,self.cancel),'reparacion')
    def association(self):self.task(W.association_report,'diagnostico')
    def volume(self):
        if not self.app.project:messagebox.showinfo('Protección','Abre el proyecto que deseas comprobar.',parent=self);return
        root=self.app.project.root;self.task(lambda:W.volume_report(root),'diagnostico')
    def portable(self):self.task(W.portable_devices,'diagnostico')
    def storage(self):
        if self.job:return
        p=self.app.project
        if p:self.task(lambda:T.storage(p),'espacio')
    def clean(self):
        if self.job or not self.app.project:return
        if not messagebox.askyesno('Limpiar temporales','Se eliminarán únicamente archivos .part de adquisiciones interrumpidas que no estén registrados como evidencia. Se mantienen los puntos de control. ¿Continuar?',parent=self):return
        p=self.app.project;self.task(lambda:T.clean_staging(p),'limpieza')
    def poll(self):
        try:kind,result=self.q.get_nowait()
        except queue.Empty:self.after(120,self.poll);return
        self.job=False;self.app.busy=False;self.stop.configure(state='disabled')
        for b in self.buttons:b.configure(state='normal')
        self.status.set('Tarea terminada.' if kind!='error' else result)
        if kind=='error':messagebox.showerror('Proyecto',result,parent=self)
        elif kind=='restaurar':self.close();self.app.load_project(str(result));return
        elif kind=='limpieza':messagebox.showinfo('Temporales',f"Archivos retirados: {result['files']}\nEspacio liberado: {result['bytes']/2**20:.2f} MiB",parent=self)
        elif kind=='espacio':messagebox.showinfo('Almacenamiento',f"Archivos: {result['files']:,}\nTamaño: {result['bytes']/2**30:.2f} GiB\nDisponible: {result['free']/2**30:.2f} GiB\nIncidencias de lectura: {len(result['errors'])}",parent=self)
        elif kind=='reparacion':messagebox.showinfo('Catálogo restaurado',str(result),parent=self)
        elif kind=='diagnostico':messagebox.showinfo('Diagnóstico',json.dumps(result,ensure_ascii=False,indent=2),parent=self)
        else:messagebox.showinfo('Respaldo verificado',str(result),parent=self)
        self.refresh();self.after(120,self.poll)
