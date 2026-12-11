"""Interfaz de escritorio, sin dependencias externas."""
import queue, threading, tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import os, sys, json
import updater
import tempfile, shutil, subprocess
import engine
import advanced
import recovery
import automatic
import sparse
import ewf
import ewf_resume, inventory_resume, sqlite_resume
import pipeline
import evidence
import case_verify
import setup_core
import trust_review
import dependencies
import dependency_health
import local_selftest
import theme
import gallery
import fragment_lab
import mp4_prefix
import ext_recovery
import ext_scan
import f2fs_inventory
import stats_view
import sqlite_lab
import profiles
import projects, project_ui, project_tools, project_manager_ui, acquisition_resume, raw_resume, usb_validation
from tkinter import simpledialog
from images import SplitImage

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Android Forensic Suite | 0.41'); self.geometry(f'1260x{min(800,self.winfo_screenheight()-60)}'); self.minsize(1000,640)
        self.q=queue.Queue(); self.cancel=threading.Event(); self.busy=False; self.last=None
        self.project=None; self.project_browser=None; self.resume_run_id=None; self.parts=[]; self.pipeline_tools={}; self.devices={}; self.scan_pending=False; self.device_choice=tk.StringVar(); self.ranges=tk.StringVar(); self.tool=tk.StringVar(value='photorec'); self.program=tk.StringVar(); self.offset=tk.StringVar(value='0'); self.inode_num=tk.StringVar(value=''); self.ext_offset=tk.StringVar(value='0'); self.f2fs_start=tk.StringVar(value='0'); self.f2fs_limit=tk.StringVar(value='4096'); self.scan_start=tk.StringVar(value='1'); self.scan_limit=tk.StringVar(value='2000000'); self.sector=tk.StringVar(value='512'); self.mode=tk.StringVar(value='profiles'); self.source=tk.StringVar(); self.output=tk.StringVar(value=str(Path.home()/'AFS_casos')); self.adb=tk.StringVar(value=''); self.serial=tk.StringVar(); self.max_mib=tk.StringVar(value='64'); self.max_hits=tk.StringVar(value='10000'); self.authorized=tk.BooleanVar(); self.sqlite=tk.BooleanVar(value=True)
        self.installed_tools=dependencies.effective_config(); self.adb.set(self.installed_tools.get('adb','')); self.pipeline_tools={k:v for k,v in self.installed_tools.items() if k in ('tsk','photorec','aleapp','exiftool')}; self.program.set(self.installed_tools.get('photorec','')); self.last_tool_mode=None
        theme.apply(self)
        outer=ttk.Frame(self,padding=12); outer.pack(fill='both',expand=True)
        header=ttk.Frame(outer);header.pack(fill='x',pady=(2,14))
        brand=ttk.Frame(header);brand.pack(side='left');ttk.Label(brand,text='AFS  /  LABORATORIO DIGITAL  •  V0.41',style='Kicker.TLabel').pack(anchor='w');ttk.Label(brand,text='Android Forensic Suite',style='Title.TLabel').pack(anchor='w')
        self.device_metric=tk.StringVar(value='—'); self.case_metric=tk.StringVar(value='Ninguno'); self.operation_metric=tk.StringVar(value='Listo')
        right=ttk.Frame(header);right.pack(side='right',anchor='n');self.project_label=ttk.Label(right,text='Sin proyecto activo',style='Sub.TLabel');self.project_label.pack(anchor='e');ttk.Button(right,text='Gestionar proyectos',style='Accent.TButton',command=self.manage_projects).pack(anchor='e',pady=(6,0))
        body=ttk.Frame(outer); body.pack(fill='both',expand=True)
        nav=ttk.Frame(body,style='Panel.TFrame',padding=10); nav.pack(side='left',fill='y',padx=(0,12))
        ttk.Label(nav,text='ESPACIO DE TRABAJO',style='MutedPanel.TLabel').pack(anchor='w',pady=(0,8))
        self.modes=[('00   Paquetes de trabajo','profiles'),('01   Teléfono automático','auto'),('02   Imagen RAW','raw'),('03   Imagen dividida','split'),('04   Android Sparse','sparse'),('05   Reconstrucción por rangos','ranges'),('06   Validación multimedia','media'),('07   Carpeta / respaldo','folder'),('08   Adquisición ADB','adb'),('09   Diagnóstico de imagen','inspect'),('10   Catálogo y cronología','catalog'),('11   Motores externos','external'),('12   Imagen E01','ewf'),('13   Análisis integrado','pipeline'),('14   Ensamblar MP4','fragments'),('15   Rescatar MP4 truncado','mp4prefix'),('16   Exportar inodo EXT4','extinode'),('17   Inventario EXT4','extscan'),('18   F2FS: NAT / SIT / checkpoint','f2fsscan'),('19   Verificar candidatos','caseverify'),('20   Verificar E01 sin exportar','ewfverify'),('21   Laboratorio SQLite','sqlitelab'),('22   Recuperación EXT4 por lotes','extbatch'),('23   Adquisición reanudable','usbresume')]
        navlist_frame=ttk.Frame(nav,style='Panel.TFrame'); self.navlist_frame=navlist_frame; self.navlist=tk.Listbox(navlist_frame,background=theme.PANEL,foreground=theme.TEXT,selectbackground=theme.BLUE,selectforeground='white',highlightthickness=0,borderwidth=0,activestyle='none',font=('Segoe UI',10),width=27,height=11,exportselection=False); self.navlist.pack(side='left',fill='x',expand=True); nav_scroll=ttk.Scrollbar(navlist_frame,orient='vertical',command=self.navlist.yview); nav_scroll.pack(side='right',fill='y'); self.navlist.configure(yscrollcommand=nav_scroll.set)
        for label,_ in self.modes:self.navlist.insert('end',label)
        self.navlist.selection_set(0)
        def select_mode(_=None):
            if self.navlist.curselection():
                new=self.modes[self.navlist.curselection()[0]][1]
                if new!=self.mode.get(): self.authorized.set(False)
                self.mode.set(new); self.update_mode()
        self.navlist.bind('<<ListboxSelect>>',select_mode)
        for label,cmd in [('Proyectos',self.manage_projects),('Paquetes de trabajo',lambda:self.choose_mode('profiles')),('Adquisición reanudable',lambda:self.choose_mode('usbresume')),('Revisar evidencias',self.project_view)]:
            ttk.Button(nav,text=label,command=cmd).pack(fill='x',pady=5)
        ttk.Separator(nav).pack(fill='x',pady=12);ttk.Label(nav,text='HERRAMIENTAS',style='MutedPanel.TLabel').pack(anchor='w',pady=(0,6))
        ttk.Button(nav,text='Módulos avanzados',command=self.toggle_advanced).pack(fill='x',pady=5)
        for label,cmd in [('Galería multimedia',self.gallery_view),('Reportes y estadísticas',self.report_menu),('Dependencias',self.dependencies_view),('Actualizaciones',self.update_program)]:ttk.Button(nav,text=label,command=cmd).pack(fill='x',pady=5)
        ttk.Label(nav,text='ESTADO',style='MutedPanel.TLabel').pack(anchor='w',pady=(22,4));ttk.Label(nav,textvariable=self.operation_metric,style='Panel.TLabel').pack(anchor='w');ttk.Label(nav,text='Dispositivos ADB',style='MutedPanel.TLabel').pack(anchor='w',pady=(12,2));ttk.Label(nav,textvariable=self.device_metric,style='Panel.TLabel').pack(anchor='w')
        outer=ttk.Frame(body); outer.pack(side='left',fill='both',expand=True)
        self.mode_title=ttk.Label(outer,text='Teléfono automático',style='Section.TLabel'); self.mode_title.pack(anchor='w',pady=(0,12))
        form=ttk.LabelFrame(outer,text=' Configuración de operación ',padding=16); form.pack(fill='x',pady=4); form.columnconfigure(1,weight=1)
        self.form=form; self.widgets=[]
        self.profile_choice=tk.StringVar(value='acquire'); self.profile_source=tk.StringVar(value='Teléfono USB')
        self.profile_panel=ttk.Frame(form); self.profile_panel.grid(row=0,column=0,columnspan=3,sticky='ew',pady=(0,7))
        ttk.Label(self.profile_panel,text='01  /  ELIGE EL OBJETIVO',style='Kicker.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,4))
        style=ttk.Style(self); style.configure('Package.TRadiobutton',background=theme.PANEL,foreground=theme.TEXT,padding=(9,10),indicatorbackground=theme.ALT,font=('Segoe UI',9,'bold')); style.map('Package.TRadiobutton',background=[('selected',theme.BLUE),('active',theme.ALT)],foreground=[('selected','white')],indicatorbackground=[('selected',theme.ACCENT)])
        for i,(key,(label,_,_)) in enumerate(profiles.PROFILES.items()):
            self.profile_panel.columnconfigure(i%4,weight=1)
            ttk.Radiobutton(self.profile_panel,text=label.split('  ',1)[-1].replace('Solo adquisición / Autopsy','Solo extracción').replace('Bases de datos SQLite','SQLite'),variable=self.profile_choice,value=key,style='Package.TRadiobutton',command=self.profile_changed).grid(row=1+i//4,column=i%4,sticky='ew',padx=2,pady=2)
        self.profile_detail=ttk.Label(self.profile_panel,text='',style='Sub.TLabel',wraplength=760); self.profile_detail.grid(row=3,column=0,columnspan=4,sticky='w',pady=(4,6))
        self.profile_types={'Teléfono USB':'usb','Carpeta / respaldo':'folder','Imagen RAW':'raw','Imagen RAW dividida':'split','Imagen E01':'ewf','Android Sparse':'sparse'}
        ttk.Label(self.profile_panel,text='02  /  TIPO DE ORIGEN',style='Kicker.TLabel').grid(row=4,column=0,columnspan=2,sticky='w')
        self.profile_type_select=ttk.Combobox(self.profile_panel,textvariable=self.profile_source,values=list(self.profile_types),state='readonly',width=25); self.profile_type_select.grid(row=4,column=2,columnspan=2,sticky='ew'); self.profile_type_select.bind('<<ComboboxSelected>>',self.profile_source_changed)
        self.profile_hint=ttk.Label(self.profile_panel,text='',style='Sub.TLabel',wraplength=760); self.profile_hint.grid(row=5,column=0,columnspan=4,sticky='w',pady=(3,0))
        def field(row,label,var,cmd=None):
            l=ttk.Label(form,text=label); l.grid(row=row+1,column=0,sticky='w',pady=1,padx=(0,8)); e=ttk.Entry(form,textvariable=var); e.grid(row=row+1,column=1,sticky='ew',pady=1); b=None
            if cmd: b=ttk.Button(form,text='Examinar',command=cmd); b.grid(row=row+1,column=2,padx=(8,0))
            return (l,e,b)
        self.srcw=field(0,'Origen',self.source,self.pick_source); self.outw=field(1,'Carpeta del proyecto',self.output,self.new_project); self.outw[1].configure(state='readonly'); self.outw[2].configure(text='Proyectos',command=self.manage_projects); self.adbw=field(2,'ADB / adb.exe',self.adb,self.pick_adb); self.serialw=field(3,'Serie ADB',self.serial)
        self.detect=ttk.Button(form,text='Detectar',command=self.detect_devices); self.detect.grid(row=4,column=2,padx=(8,0))
        self.device_label=ttk.Label(form,text='Dispositivo detectado'); self.device_label.grid(row=13,column=0,sticky='w'); self.device_select=ttk.Combobox(form,textvariable=self.device_choice,state='readonly'); self.device_select.grid(row=13,column=1,columnspan=2,sticky='ew'); self.device_select.bind('<<ComboboxSelected>>',lambda _:self.authorized.set(False)); self.device_hint=ttk.Label(form,text='Pulsa Detectar tras revisar ADB.',wraplength=650,style='Sub.TLabel'); self.device_hint.grid(row=14,column=1,columnspan=2,sticky='w')
        self.capw=field(4,'Máximo MiB / archivo',self.max_mib); self.hitsw=field(5,'Máximo de firmas',self.max_hits)
        self.sqlw=ttk.Checkbutton(form,text='Analizar bases SQLite detectadas',variable=self.sqlite); self.sqlw.grid(row=7,column=0,columnspan=3,sticky='w')
        self.tool_label=ttk.Label(form,text='Motor externo'); self.tool_label.grid(row=8,column=0,sticky='w'); self.tool_select=ttk.Combobox(form,textvariable=self.tool,values=list(advanced.TOOLS),state='readonly'); self.tool_select.grid(row=8,column=1,sticky='ew'); self.tool_select.bind('<<ComboboxSelected>>',lambda _:self.update_mode())
        self.programw=field(8,'Ejecutable / JAR / script',self.program,self.pick_program); self.offsetw=field(9,'Offset en sectores (TSK)',self.offset); self.sectorw=field(10,'Tamaño de sector',self.sector); self.inodew=field(15,'Número de inodo',self.inode_num); self.extoffsetw=field(16,'Offset partición (bytes)',self.ext_offset); self.scanstartw=field(17,'Inodo inicial',self.scan_start); self.scanlimitw=field(18,'Máximo inodos',self.scan_limit); self.f2fsstartw=field(19,'Bloque inicial de tablas',self.f2fs_start); self.f2fslimitw=field(20,'Máximo bloques de tablas',self.f2fs_limit)
        self.resume_hint=ttk.Label(form,text='Reanuda desde un prefijo verificado cuando es compatible.',style='Sub.TLabel',wraplength=720);self.resume_hint.grid(row=22,column=0,columnspan=3,sticky='w',pady=6)
        self.capability_btn=ttk.Button(form,text="Diagnóstico del teléfono",command=self.device_capabilities);self.capability_btn.grid(row=23,column=0,columnspan=3,sticky="w",pady=4)
        self.pipeline_button=ttk.Button(form,text='Configurar motores opcionales',command=self.configure_pipeline); self.pipeline_button.grid(row=15,column=1,sticky='w'); self.rangesw=field(11,'Archivo de rangos (TXT)',self.ranges,lambda:self.pick_ranges()); self.authw=ttk.Checkbutton(outer,text='Confirmo que soy propietario de los datos o tengo autorización expresa.',variable=self.authorized); self.authw.pack(anchor='w')
        buttons=ttk.Frame(outer); buttons.pack(fill='x',pady=4); self.startb=ttk.Button(buttons,text='Iniciar operación',style='Accent.TButton',command=self.start); self.startb.pack(side='left'); self.stopb=ttk.Button(buttons,text='Cancelar',command=self.cancel.set,state='disabled'); self.stopb.pack(side='left',padx=8); self.openb=ttk.Button(buttons,text='Revisar resultados',command=self.open_case,state='disabled'); self.openb.pack(side='right'); ttk.Button(buttons,text='Registro de actividad',command=self.toggle_log).pack(side='right',padx=8)

        self.progress=ttk.Progressbar(outer,mode='determinate',value=0); self.progress.pack(fill='x')
        self.status=ttk.Label(outer,text='Listo. Selecciona una copia o un dispositivo autorizado.'); self.status.pack(anchor='w',pady=3)
        logbox=ttk.Frame(outer); self.logbox=logbox; self.log_visible=False; self.logview=theme.log_widget(logbox,height=3,wrap='word',state='disabled',font=('Consolas',10)); self.logview.pack(side='left',fill='both',expand=True); bar=ttk.Scrollbar(logbox,command=self.logview.yview); bar.pack(side='right',fill='y'); self.logview.configure(yscrollcommand=bar.set)
        self.append('AFS 0.41 | Motor local inicializado.\nSelecciona un módulo y confirma la autorización para comenzar.'); self.adb.trace_add('write',self.reset_devices); self.source.trace_add('write',lambda *_:self.authorized.set(False)); self.update_mode(); self.after(100,self.poll);  self.protocol('WM_DELETE_WINDOW',self.close)
    def manage_projects(self):
        if self.can_switch():project_manager_ui.Manager(self)
    def choose_mode(self,mode):
        if self.busy:return
        if mode!='usbresume':self.resume_run_id=None;self.resume_hint.configure(text='Reanuda desde un prefijo verificado cuando es compatible.')
        self.mode.set(mode);self.navlist.selection_clear(0,'end');self.navlist.selection_set(next(i for i,(_,m) in enumerate(self.modes) if m==mode));self.authorized.set(False);self.update_mode()
    def toggle_advanced(self):
        if self.busy:return
        w=tk.Toplevel(self);w.title('AFS | Herramientas especializadas');w.geometry('650x610');w.transient(self);w.grab_set();f=ttk.Frame(w,padding=20);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Herramientas avanzadas',style='Section.TLabel').pack(anchor='w',pady=(0,4));ttk.Label(f,text='Selecciona el motor especializado que necesitas.',style='Sub.TLabel').pack(anchor='w',pady=(0,12))
        tree=ttk.Treeview(f,show='tree',selectmode='browse');tree.pack(fill='both',expand=True);groups={'Adquisición y almacenamiento':('auto','adb','raw','split','sparse','ewf','ewfverify','inspect'),'Análisis y recuperación':('folder','catalog','pipeline','external','sqlitelab','extinode','extscan','extbatch','f2fsscan'),'Multimedia e integridad':('ranges','media','fragments','mp4prefix','caseverify')}
        for group,modes in groups.items():
            parent=tree.insert('','end',text=group,open=True)
            for label,m in self.modes:
                if m in modes:tree.insert(parent,'end',iid=m,text=label.split('   ',1)[-1])
        def use():
            selected=tree.selection()
            if selected and selected[0] in dict((m,l) for l,m in self.modes):w.destroy();self.choose_mode(selected[0])
        tree.bind('<Double-1>',lambda _:use());ttk.Button(f,text='Abrir módulo',style='Accent.TButton',command=use).pack(anchor='e',pady=(12,0))
    def toggle_log(self):
        self.log_visible=not self.log_visible
        if self.log_visible:self.logbox.pack(fill='both',expand=True,pady=(8,0))
        else:self.logbox.pack_forget()
    def report_menu(self):
        w=tk.Toplevel(self);w.title('Herramientas de resultados');f=ttk.Frame(w,padding=20);f.pack(fill='both',expand=True)
        for text,fn in [('Reportes',self.report_view),('Estadísticas',self.stats_view),('Visor hexadecimal',self.hex_view)]:ttk.Button(f,text=text,command=lambda fn=fn:(w.destroy(),fn())).pack(fill='x',pady=4)
    def prepare_resume(self,r):
        self.resume_run_id=r['id'];settings=json.loads(r['settings']);self.profile_choice.set(r['profile']);self.profile_source.set('Teléfono USB' if settings['kind']=='usb' else 'Carpeta / respaldo');self.source.set('' if settings['kind']=='usb' else r['source']);self.choose_mode('usbresume');self.status.configure(text='Reanudación preparada. Confirma el origen y la autorización.');self.resume_hint.configure(text='Reanudando '+r['id'][:8]+' · no se sobrescriben archivos verificados.')
    def prepare_scan_resume(self,r):
        settings=json.loads(r['settings']);self.choose_mode(r['mode'])
        if r['mode']=='profiles':
            self.profile_choice.set(r['profile']);self.profile_source.set(next(k for k,v in self.profile_types.items() if v==settings['kind']));self.update_mode()
        self.resume_run_id=r['id'];self.parts=settings.get('parts',[]);self.source.set(r['source']);self.max_mib.set(settings['cap']);self.max_hits.set(settings['hits']);
        if r['mode'] in ('extscan','f2fsscan'):
            self.ext_offset.set(str(settings['offset']));(self.scan_start if r['mode']=='extscan' else self.f2fs_start).set(str(settings['first']));(self.scan_limit if r['mode']=='extscan' else self.f2fs_limit).set(str(settings['limit']))
        self.authorized.set(False);self.status.configure(text='Escaneo reanudable seleccionado. Confirma la autorización y pulsa Iniciar.');self.startb.configure(text='Reanudar escaneo')
    def acquisition_usb(self):return self.mode.get()=='usbresume' and self.profile_kind()=='usb'
    def show(self,widgets,visible):
        for w in widgets:
            if w: w.grid() if visible else w.grid_remove()
    def update_mode(self):
        m=self.mode.get(); self.mode_title.configure(text=next((label for label,value in self.modes if value==m),m)); key=(m,self.tool.get() if m=='external' else 'ffprobe' if m=='media' else '')
        if key!=self.last_tool_mode:
            if m in ('external','media'): self.program.set(self.installed_tools.get(key[1],''))
            self.last_tool_mode=key
        self.show(self.srcw,m not in ('adb','auto')); self.show(self.adbw,m in ('adb','auto')); self.show(self.serialw,m=='adb'); self.show((self.detect,),m in ('adb','auto')); self.show((self.device_label,self.device_select,self.device_hint),m=='auto'); self.startb.configure(text='Iniciar análisis automático' if m=='auto' else 'Iniciar operación'); self.show(self.capw,m in ('raw','split','pipeline')); self.show(self.hitsw,m in ('raw','split','pipeline')); self.show((self.pipeline_button,),m=='pipeline'); self.show((self.sqlw,),m=='folder'); self.show((self.tool_label,self.tool_select),m=='external'); self.show(self.programw,m in ('external','media')); self.show(self.rangesw,m=='ranges'); self.show(self.inodew,m=='extinode'); self.show(self.extoffsetw,m in ('extinode','extscan','extbatch','f2fsscan')); self.show(self.f2fsstartw,m=='f2fsscan'); self.show(self.f2fslimitw,m=='f2fsscan'); self.show(self.scanstartw,m in ('extscan','extbatch')); self.show(self.scanlimitw,m in ('extscan','extbatch')); self.show(self.offsetw,m=='external' and self.tool.get()=='tsk'); self.show(self.sectorw,m in ('inspect','pipeline') or (m=='external' and self.tool.get()=='tsk'))
        self.detect.grid_configure(row=4 if m=='adb' else 13,column=2); self.device_select.grid_configure(columnspan=1)
        self.show((self.detect,),m in ('adb','auto')); self.show((self.device_select,),m=='auto')
        self.show((self.capability_btn,),m=='auto' or (m in ('profiles','usbresume') and self.profile_kind()=='usb'));self.show((self.profile_panel,),m in ('profiles','usbresume'));self.show((self.resume_hint,),m=='usbresume')
        if m=='usbresume' and self.profile_kind() not in ('usb','folder'):self.profile_source.set('Teléfono USB')
        self.profile_type_select.configure(values=('Teléfono USB','Carpeta / respaldo') if m=='usbresume' else tuple(self.profile_types))
        if m in ('profiles','usbresume'):
            kind=self.profile_kind(); profile=self.profile_choice.get(); usb=kind=='usb'
            self.profile_detail.configure(text=profiles.PROFILES[profile][1]); self.profile_hint.configure(text='USB: se copia primero todo el almacenamiento compartido accesible; no es una imagen física.' if usb else 'Se trabaja sobre una copia local. Las firmas no demuestran que un archivo fue eliminado.')
            self.show(self.srcw,not usb); self.show(self.adbw,usb); self.show((self.detect,self.device_label,self.device_select,self.device_hint),usb)
            self.show(self.capw,not usb and kind!='folder' and profile!='acquire'); self.show(self.hitsw,not usb and kind!='folder' and profile!='acquire')
            self.startb.configure(text='Reanudar adquisición' if m=='usbresume' and self.resume_run_id else 'Iniciar adquisición' if m=='usbresume' else 'Ejecutar paquete seleccionado')
            if m=='usbresume':
                self.profile_detail.configure(text='Copia de archivos existentes por categoría; selección inicial por extensión. No analiza eliminados.')
                self.profile_hint.configure(text='USB autorizado o carpeta local. SHA-256 en origen y destino, inventario fijo y puntos de control por archivo y prefijo verificable.')
                self.show(self.capw,False);self.show(self.hitsw,False)
    def profile_kind(self):
        return self.profile_types[self.profile_source.get()]
    def profile_source_changed(self,_=None):
        self.source.set(''); self.parts=[]; self.authorized.set(False); self.update_mode()
    def profile_changed(self):
        self.authorized.set(False); self.update_mode()
    def profile_usb(self):
        return self.mode.get() in ('profiles','usbresume') and self.profile_kind()=='usb'
    def dependencies_view(self):
        win=tk.Toplevel(self); win.title('Centro de dependencias'); win.geometry('1040x550'); win.configure(background=theme.BG)
        ttk.Label(win,text='Centro de dependencias',style='Title.TLabel',padding=10).pack(anchor='w')
        ttk.Label(win,text='Inventario pasivo: no ejecuta herramientas ni verifica su autenticidad.',wraplength=750,padding=8).pack(anchor='w')
        table=ttk.Treeview(win,columns=('name','status','path','detail'),show='headings'); xscroll=ttk.Scrollbar(win,orient='horizontal',command=table.xview); table.configure(xscrollcommand=xscroll.set); xscroll.pack(side='bottom',fill='x',padx=10); table.pack(fill='both',expand=True,padx=10)
        for c,label,width in [('name','Motor',180),('status','Estado',120),('path','Ubicación',225),('detail','Diagnóstico',260)]: table.heading(c,text=label); table.column(c,width=width)
        q=queue.Queue()
        def detect():
            try: q.put({k:v for k,v in trust_review.inventory(dependencies.effective_config()).items() if k in dependencies.LABELS})
            except Exception as exc: q.put(exc)
        def refresh():
            if not win.winfo_exists():return
            try: result=q.get_nowait()
            except queue.Empty: win.after(150,refresh);return
            if isinstance(result,Exception): messagebox.showerror('Dependencias',str(result),parent=win);return
            for item in table.get_children():table.delete(item)
            for k,v in result.items():table.insert('','end',values=(dependencies.LABELS[k],v['estado'],v['ruta'],v['detalle']))
        def installer():
            if getattr(sys,'frozen',False):
                subprocess.Popen([sys.executable,'--dependencias'],cwd=str(Path(sys.executable).parent))
                return
            subprocess.Popen([sys.executable,str(Path(__file__).with_name('setup_gui.py'))]);
        def again():
            if not self.busy:
                updated=dependencies.effective_config()
                self.installed_tools.update(updated)
                self.pipeline_tools.update({k:v for k,v in updated.items() if k in ('tsk','photorec','aleapp','exiftool')})
                if 'adb' in updated and self.adb.get()!=updated['adb']: self.adb.set(updated['adb'])
                if not self.program.get():
                    key=self.tool.get() if self.mode.get()=='external' else 'ffprobe' if self.mode.get()=='media' else ''
                    if key in updated: self.program.set(updated[key])
            threading.Thread(target=detect,daemon=True).start(); win.after(100,refresh)
        def selftest():
            if not messagebox.askyesno('Autoprueba','Ejecuta herramientas locales. Continúa únicamente si revisaste su procedencia y Norton no las bloquea.',parent=win):return
            test_button.configure(state='disabled'); result_queue=queue.Queue()
            def worker():
                try: result_queue.put(local_selftest.run(dependencies.effective_config()))
                except Exception as exc: result_queue.put(exc)
            def finish():
                if not win.winfo_exists(): return
                try: report=result_queue.get_nowait()
                except queue.Empty: win.after(150,finish); return
                test_button.configure(state='normal')
                if isinstance(report,Exception): messagebox.showerror('Autoprueba',str(report),parent=win); return
                panel=tk.Toplevel(win); panel.title('Autoprueba local'); panel.geometry('690x420')
                ttk.Label(panel,text='Autoprueba con datos sintéticos',style='Title.TLabel',padding=10).pack(anchor='w')
                text=theme.log_widget(panel,wrap='word'); text.pack(fill='both',expand=True,padx=10,pady=8)
                text.insert('end',json.dumps(report,ensure_ascii=False,indent=2)); text.configure(state='disabled')
                def save():
                    path=filedialog.asksaveasfilename(parent=panel,defaultextension='.json',filetypes=[('JSON','*.json')],initialfile='autoprueba.json')
                    if path:
                        try: Path(path).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                        except OSError as exc: messagebox.showerror('Guardar',str(exc),parent=panel)
                ttk.Button(panel,text='Guardar informe JSON',command=save).pack(pady=8)
            threading.Thread(target=worker,daemon=True).start(); win.after(150,finish)
        bar=ttk.Frame(win,padding=10); bar.pack(fill='x'); ttk.Button(bar,text='Volver a detectar',command=again).pack(side='left'); test_button=ttk.Button(bar,text='Autoprueba local',command=selftest); test_button.pack(side='left',padx=8); ttk.Button(bar,text='Abrir instalador',style='Accent.TButton',command=installer).pack(side='right'); again()
    def configure_pipeline(self):
        win=tk.Toplevel(self); win.title('Motores opcionales del análisis integrado'); win.transient(self); win.grab_set()
        ttk.Label(win,text='Selecciona solo ejecutables de fuentes oficiales. Deja vacío para omitir.\nRAW/E01: TSK y PhotoRec. Carpeta: ALEAPP y ExifTool.',padding=10).pack(anchor='w')
        grid=ttk.Frame(win,padding=10); grid.pack(fill='x'); grid.columnconfigure(1,weight=1); variables={}
        for i,tool in enumerate(('tsk','photorec','aleapp','exiftool')):
            v=tk.StringVar(value=self.pipeline_tools.get(tool,'')); variables[tool]=v
            ttk.Label(grid,text=tool).grid(row=i,column=0,sticky='w'); ttk.Entry(grid,textvariable=v,width=58).grid(row=i,column=1,sticky='ew',pady=3)
            def pick(t=tool,var=v):
                p=filedialog.askdirectory(parent=win) if t=='tsk' else filedialog.askopenfilename(parent=win)
                if p: var.set(p)
            ttk.Button(grid,text='Examinar',command=pick).grid(row=i,column=2,padx=5)
        def save():
            self.pipeline_tools={k:v.get().strip() for k,v in variables.items() if v.get().strip()}; win.destroy()
        ttk.Button(win,text='Guardar selección',command=save).pack(pady=8)
    def gallery_view(self):
        path=filedialog.askdirectory(title="Selecciona carpeta de evidencias",initialdir=str(self.last or Path.home()))
        if path: gallery.Gallery(self,path,self.installed_tools)
    def evidence_view(self):
        path=filedialog.askdirectory(title='Selecciona carpeta de caso',initialdir=str(self.last or Path.home()))
        if not path: return
        win=tk.Toplevel(self); win.title('Explorador de evidencias (solo lectura)'); win.geometry('920x600')
        toolbar=ttk.Frame(win,padding=8); toolbar.pack(fill='x'); query=tk.StringVar(); kind=tk.StringVar(value='todos'); state=ttk.Label(win,text=''); state.pack(anchor='w',padx=8)
        ttk.Label(toolbar,text='Buscar ruta').pack(side='left'); ttk.Entry(toolbar,textvariable=query,width=28).pack(side='left',padx=5)
        ttk.Combobox(toolbar,textvariable=kind,values=('todos','imagen','video','audio','documento','base_datos','reporte','otro'),state='readonly',width=15).pack(side='left')
        frame=ttk.Frame(win); frame.pack(fill='both',expand=True)
        tree=ttk.Treeview(frame,columns=('ruta','bytes','tipo'),show='headings'); scroll=ttk.Scrollbar(frame,command=tree.yview); tree.configure(yscrollcommand=scroll.set); tree.pack(side='left',fill='both',expand=True); scroll.pack(side='right',fill='y')
        for col,label,width in [('ruta','Ruta relativa',600),('bytes','Bytes',120),('tipo','Categoría (extensión)',150)]: tree.heading(col,text=label); tree.column(col,width=width,stretch=col=='ruta')
        details=tk.Text(win,height=10,wrap='word',state='disabled'); details.pack(fill='both',padx=8,pady=8)
        iterator=None; total=0; current={}
        def next_page():
            nonlocal total
            tree.delete(*tree.get_children()); current.clear(); found=0; scanned=0; end=False
            try:
                while found<200 and scanned<10000:
                    row=next(iterator,None)
                    if row is None: end=True; break
                    scanned+=1
                    if query.get().casefold() not in row[0].casefold() or kind.get() not in ('todos',row[2]): continue
                    item=tree.insert('', 'end',values=row); current[item]=row[0]; found+=1
                total+=found; state.configure(text=f'{found} en esta página | {total} encontrados | '+('Fin' if end else 'Siguiente para continuar')); nxt.configure(state='disabled' if end else 'normal')
            except Exception as exc: state.configure(text=str(exc)); nxt.configure(state='disabled')
        def reset():
            nonlocal iterator,total
            iterator=iter(evidence.iter_files(path)); total=0; next_page()
        def view():
            chosen=tree.selection()
            if not chosen: return
            rel=current[chosen[0]]
            try:
                text,cut=evidence.preview(path,rel); text+= '\n[Vista truncada]' if cut else ''
            except (OSError,ValueError) as exc: text=str(exc)
            details.configure(state='normal'); details.delete('1.0','end'); details.insert('1.0',text); details.configure(state='disabled')
        def view_image():
            chosen=tree.selection()
            if not chosen: return
            if not messagebox.askyesno('Vista de imagen','Se decodificará una imagen de la copia. Utiliza un entorno aislado si el archivo no es confiable. ¿Continuar?',parent=win): return
            try:
                try:
                    from PIL import ImageTk
                    image,w,h=evidence.pillow_preview(path,current[chosen[0]])
                    photo=ImageTk.PhotoImage(image,master=win)
                except ImportError:
                    import base64
                    data,fmt,w,h=evidence.image_preview_data(path,current[chosen[0]])
                    photo=tk.PhotoImage(master=win,data=base64.b64encode(data).decode('ascii'),format=fmt)
                    factor=max(1,(max(w,h)+639)//640); photo=photo.subsample(factor,factor)
                imagewin=tk.Toplevel(win); imagewin.configure(background=theme.BG); imagewin.title(f'Vista de imagen | {w} × {h}'); label=ttk.Label(imagewin,image=photo); label.image=photo; label.pack(padx=10,pady=10)
            except (OSError,ValueError,tk.TclError) as exc: messagebox.showerror('Vista de imagen',str(exc),parent=win)
        ttk.Button(toolbar,text='Galería multimedia',command=lambda:gallery.Gallery(self,path,self.installed_tools)).pack(side='right',padx=4)
        ttk.Button(toolbar,text='Vista de imagen',command=view_image).pack(side='right',padx=4)
        ttk.Button(toolbar,text='Buscar / reiniciar',command=reset).pack(side='left',padx=5); nxt=ttk.Button(toolbar,text='Siguiente',command=next_page); nxt.pack(side='left'); ttk.Button(toolbar,text='Vista texto',command=view).pack(side='right'); reset()
    def stats_view(self):
        root=self.last or filedialog.askdirectory(title='Selecciona una carpeta de resultados')
        if root: stats_view.show(self,root)
    def pick_dir(self,var):
        p=filedialog.askdirectory();
        if p: var.set(p)
    def pick_ranges(self):
        p=filedialog.askopenfilename(filetypes=[('Texto','*.txt'),('Todos','*')]);
        if p: self.ranges.set(p)
    def pick_source(self):
        if self.mode.get() in ('profiles','usbresume'):
            kind=self.profile_kind()
            if kind=='split': self.pick_parts(); return
            if kind=='folder': self.pick_dir(self.source); return
        if self.mode.get()=='split': self.pick_parts(); return
        if self.mode.get()=='sqlitelab':
            p=filedialog.askopenfilename(filetypes=[('Bases SQLite','*.db *.sqlite *.sqlite3'),('Todos','*')])
            if p:self.source.set(p)
            return
        if self.mode.get() in ('folder','catalog','fragments','caseverify') or (self.mode.get()=='pipeline' and messagebox.askyesno('Origen','¿Seleccionar carpeta? No = seleccionar RAW o E01.')): self.pick_dir(self.source)
        elif self.mode.get()=='external' and self.tool.get() in ('aleapp','exiftool') and messagebox.askyesno('Origen','¿Seleccionar carpeta? No = seleccionar archivo.'): self.pick_dir(self.source)
        else:
            p=filedialog.askopenfilename(filetypes=[('Imágenes RAW / binarias','*.img *.raw *.dd *.bin *.E01 *.e01'),('Todos los archivos','*')]);
            if p: self.source.set(p)
    def pick_parts(self):
        paths=list(filedialog.askopenfilenames(title='Selecciona partes de la imagen RAW'))
        if not paths: return
        w=tk.Toplevel(self); w.title('Confirma el orden exacto de las partes'); w.geometry('790x360'); w.transient(self); w.grab_set()
        ttk.Label(w,text='Reordena según el orden original de adquisición, no por tamaño.').pack(anchor='w',padx=10,pady=8)
        lb=tk.Listbox(w,selectmode='browse'); lb.pack(fill='both',expand=True,padx=10)
        for p in paths: lb.insert('end',p)
        def move(delta):
            selected=lb.curselection()
            if not selected: return
            i=selected[0]; j=i+delta
            if 0<=j<lb.size():
                value=lb.get(i); lb.delete(i); lb.insert(j,value); lb.selection_set(j)
        def accept():
            try: image=SplitImage(lb.get(0,'end'))
            except (ValueError,OSError) as e: messagebox.showerror('Partes',str(e),parent=w); return
            self.parts=list(map(str,image.parts)); self.source.set(' | '.join(self.parts)); w.destroy()
        b=ttk.Frame(w); b.pack(fill='x',padx=10,pady=8)
        ttk.Button(b,text='Subir',command=lambda:move(-1)).pack(side='left'); ttk.Button(b,text='Bajar',command=lambda:move(1)).pack(side='left',padx=5); ttk.Button(b,text='Confirmar orden',command=accept).pack(side='right')
    def pick_program(self):
        if self.mode.get()=='external' and self.tool.get()=='tsk': self.pick_dir(self.program)
        else:
            p=filedialog.askopenfilename()
            if p: self.program.set(p)
    def pick_adb(self):
        p=filedialog.askopenfilename(filetypes=[('ADB','adb.exe'),('Todos','*')]);
        if p: self.adb.set(p)
    def append(self,msg):
        self.logview.configure(state='normal'); self.logview.insert('end',str(msg)+'\n'); self.logview.see('end'); self.logview.configure(state='disabled')
    def launch(self,func,detect=False):
        if self.busy: return
        self.busy=True; self.operation_metric.set('En curso'); self.cancel.clear(); self.device_select.configure(state='disabled'); self.startb.configure(state='disabled'); self.detect.configure(state='disabled'); self.stopb.configure(state='disabled' if detect else 'normal'); self.progress.configure(mode='indeterminate'); self.progress.start(12); self.status.configure(text='Operación en curso…')
        def worker():
            try: self.q.put(('devices' if detect else 'done',func()))
            except Exception as e: self.q.put(('error',str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def reset_devices(self,*_):
        self.devices={}; self.device_choice.set(''); self.authorized.set(False); self.device_select.configure(values=()); self.device_hint.configure(text='Pulsa Detectar para comprobar la nueva ruta de ADB.')
    def auto_tick(self):
        if (self.mode.get()=='auto' or self.profile_usb()) and not self.busy: self.scan_devices()
        self.after(2500,self.auto_tick)
    def scan_devices(self):
        if self.scan_pending or self.busy: return
        self.scan_pending=True; adb=self.adb.get().strip()
        def worker():
            try: self.q.put(('auto_devices',(adb,automatic.discover(adb),None)))
            except Exception as exc: self.q.put(('auto_devices',(adb,[],str(exc))))
        threading.Thread(target=worker,daemon=True).start()
    def update_devices(self,result):
        self.scan_pending=False; adb,devices,error=result
        if adb!=self.adb.get().strip() or (self.mode.get()!='auto' and not self.profile_usb()) or self.busy: return
        old=self.devices.get(self.device_choice.get()); self.devices={automatic.label(d):d for d in devices}; self.device_select.configure(values=list(self.devices));
        self.device_metric.set(str(len(devices)) if not error else 'Sin ADB'); new=next((k for k,d in self.devices.items() if old and d==old), '')
        if not new and len(self.devices)==1: new=next(iter(self.devices))
        if self.devices.get(new)!=old: self.authorized.set(False)
        self.device_choice.set(new)
        self.device_hint.configure(text=error or ('Selecciona un dispositivo listo y confirma autorización.' if devices else 'Conecta el teléfono por USB y habilita/autoriza depuración USB.'))
    def device_capabilities(self):
        if self.busy:return
        device=self.devices.get(self.device_choice.get())
        if not self.authorized.get() or not device or device.get('state')!='device':messagebox.showwarning('Diagnóstico','Selecciona y autoriza un teléfono listo.');return
        adb=self.adb.get().strip();self.busy=True;self.cancel.clear();self.startb.configure(state='disabled');self.stopb.configure(state='normal');self.status.configure(text='Comprobando capacidades…')
        def work():
            try:self.q.put(('capabilities',acquisition_resume.Android(adb,device,True).capabilities(self.cancel)))
            except Exception as exc:self.q.put(('error',str(exc)))
        threading.Thread(target=work,daemon=True).start()
    def usb_fixture_test(self):
        if self.busy:return
        device=self.devices.get(self.device_choice.get())
        if not device or device.get('state')!='device':messagebox.showwarning('Prueba USB','Selecciona un teléfono autorizado.');return
        if not messagebox.askyesno('Prueba USB','Usa solamente tu teléfono de prueba. Copia manualmente el archivo demo/AFS_USB_TEST.bin a Download/AFS_USB_TEST.bin mediante el Explorador. La prueba solo leerá ese archivo. ¿Confirmas autorización y que ya lo copiaste?'):return
        adb=self.adb.get().strip();self.busy=True;self.cancel.clear();self.startb.configure(state='disabled');self.stopb.configure(state='normal');self.status.configure(text='Prueba USB con archivo sintético…')
        def work():
            try:self.q.put(('usb_validation',usb_validation.run(acquisition_resume.Android(adb,device,True),self.cancel)))
            except Exception as exc:self.q.put(('error',str(exc)))
        threading.Thread(target=work,daemon=True).start()
    def detect_devices(self):
        path=Path(self.adb.get().strip())
        if not path.is_absolute() or not path.is_file() or not trust_review.plain_path(path):
            messagebox.showwarning('ADB','Selecciona la ruta absoluta de ADB oficial revisado antes de detectar.');return
        if not messagebox.askyesno('ADB','Se ejecutará el ADB seleccionado. Continúa solo si has comprobado su origen y el antivirus no lo bloquea.'):return
        if self.mode.get()=='auto' or self.profile_usb(): self.scan_devices(); return
        adb=self.adb.get().strip(); self.launch(lambda:engine.adb_devices(adb),True)
    def start(self):
        if self.busy: return
        if self.project_browser and self.project_browser.winfo_exists() and self.project_browser.working: messagebox.showwarning('Proyecto','Espera la operación del catálogo.'); return
        if not self.project: messagebox.showwarning('Proyecto','Crea o abre un proyecto antes de iniciar.'); return
        if not self.authorized.get(): messagebox.showwarning('Autorización','Confirma que tienes permiso para examinar estos datos.'); return
        m=self.mode.get(); src=self.source.get().strip(); out=self.output.get().strip(); adb=self.adb.get().strip(); serial=self.serial.get().strip(); sql=self.sqlite.get(); log=lambda s:project_log(s)
        if not out or (m not in ('adb','auto') and not self.profile_usb() and not src) or (m=='adb' and (not serial or not adb)): messagebox.showwarning('Datos faltantes','Completa los campos requeridos.'); return
        if m=='usbresume':
            kind=self.profile_kind();profile=self.profile_choice.get();device=self.devices.get(self.device_choice.get()) if kind=='usb' else None
            if kind=='usb' and (not device or device['state']!='device'):messagebox.showwarning('Dispositivo','Selecciona un teléfono listo y autorizado.');return
            if not messagebox.askyesno('Adquisición reanudable','Copia los archivos existentes accesibles según el paquete. Requiere comprobar SHA-256 del origen y de la copia. ¿Continuar?'):return
            func=lambda:acquisition_resume.run(acquisition_resume.Android(adb,device,True) if kind=='usb' else acquisition_resume.Folder(src),out,profile,authorized=True,log=project_log,cancel=self.cancel,progress=lambda n,t,b,tb:self.q.put(('acq_progress',(n,t,b,tb))))
        elif m=='profiles':
            kind=self.profile_kind(); profile=self.profile_choice.get(); device=None; source=src
            if kind=='usb':
                device=self.devices.get(self.device_choice.get())
                if not device or device['state']!='device': messagebox.showwarning('Dispositivo','Selecciona un teléfono listo y autorizado.'); return
            if kind=='split':
                if not self.parts or src!=' | '.join(self.parts): messagebox.showwarning('Partes','Confirma el orden de los segmentos.'); return
                source=tuple(self.parts)
            try:
                cap=int(self.max_mib.get()) if kind not in ('usb','folder') and profile!='acquire' else 64; hits=int(self.max_hits.get()) if kind not in ('usb','folder') and profile!='acquire' else 10000
            except ValueError: messagebox.showwarning('Límites','Introduce números enteros.'); return
            scope='Se copiará todo el almacenamiento compartido accesible antes de aplicar el perfil. Requiere espacio para la copia y resultados.' if kind=='usb' else 'Se procesará el origen local seleccionado; los resultados se guardarán en un caso independiente.'
            if not messagebox.askyesno('Confirmar paquete',profiles.PROFILES[profile][0]+'\n'+scope+'\n¿Continuar?'): return
            config=dict(self.installed_tools)
            if kind in ('raw','split') and profile in ('photos','videos','media','audio','documents'):
                func=lambda:raw_resume.run(SplitImage(source) if kind=='split' else source,out,cap,hits,log,self.cancel,authorized=True,progress=lambda n,t:self.q.put(('raw_progress',(n,t))),kinds=profiles.PROFILES[profile][2])
            else:func=lambda:profiles.run(profile,kind,source,out,authorized=True,adb=adb,device=device,config=config,cap=cap,hits=hits,log=project_log,cancel=self.cancel,review=True)
        elif m=='auto':
            device=self.devices.get(self.device_choice.get())
            if not device or device['state']!='device': messagebox.showwarning('Dispositivo','Selecciona un dispositivo listo y autoriza la conexión en Android.'); return
            if not messagebox.askyesno('Confirmar adquisición',f"Dispositivo: {device['model'] or 'Android'}\nSerie: {device['serial']}\nSe copiará y analizará el almacenamiento compartido accesible. ¿Continuar?"): return
            func=lambda:automatic.automatic_case(adb,device['serial'],out,log,self.cancel,authorized=True,expected_transport=device['transport_id'])
        elif m in ('raw','split'):
            if m=='split' and (not self.parts or src!=' | '.join(self.parts)):
                messagebox.showwarning('Partes','Selecciona las partes con Examinar y confirma su orden.'); return
            try: cap=int(self.max_mib.get()); hits=int(self.max_hits.get())
            except ValueError: messagebox.showwarning('Límites','Introduce números enteros.'); return
            parts=tuple(self.parts)
            func=lambda:raw_resume.run(SplitImage(parts) if m=='split' else src,out,cap,hits,log,self.cancel,authorized=True,progress=lambda n,t:self.q.put(('raw_progress',(n,t))))
        elif m=='fragments':
            if not messagebox.askyesno('Ensamblar MP4','Carpeta con init.mp4 y segmentos .m4s o .mp4 del mismo video. Se ordenan por secuencia y se rechazan huecos. ¿Confirmas su procedencia y autorizas la decodificación local?'): return
            config=dict(self.installed_tools)
            func=lambda:fragment_lab.assemble(src,out,config,self.cancel,log)
        elif m=='mp4prefix':
            if not messagebox.askyesno('Rescate MP4','Se analizará una copia local autorizada y se validarán segmentos completos. No se modificará el origen. ¿Continuar?'): return
            config=dict(self.installed_tools)
            func=lambda:mp4_prefix.rescue(src,out,config,self.cancel,log)
        elif m=='f2fsscan':
            try: off=int(self.ext_offset.get()); first=int(self.f2fs_start.get()); limit=int(self.f2fs_limit.get())
            except ValueError: messagebox.showwarning('F2FS','Introduce valores enteros.'); return
            if not messagebox.askyesno('Diagnóstico F2FS','Solo sobre una imagen local autorizada. Analiza tablas físicas sin determinar asignación actual ni extraer datos. ¿Continuar?'): return
            func=lambda:inventory_resume.run(src,out,m,off,first,limit,log,self.cancel,authorized=True)
        elif m=='extbatch':
            try: off=int(self.ext_offset.get()); first=int(self.scan_start.get()); limit=int(self.scan_limit.get())
            except ValueError: messagebox.showwarning('EXT4','Introduce valores enteros.'); return
            if not messagebox.askyesno('Recuperación EXT4 por lotes','Se exportarán hasta 100 candidatos residuales, con límite total de 1 GiB. Solo una imagen local autorizada. ¿Continuar?'): return
            func=lambda:ext_scan.recover_batch(src,out,off,first,limit,log=log,cancel=self.cancel)
        elif m=='extscan':
            try: off=int(self.ext_offset.get()); first=int(self.scan_start.get()); limit=int(self.scan_limit.get())
            except ValueError: messagebox.showwarning('EXT4','Introduce valores enteros.'); return
            if not messagebox.askyesno('Inventario EXT4','Solo sobre una imagen local autorizada. Se generará un catálogo de metadatos, sin exportar contenido. ¿Continuar?'): return
            func=lambda:inventory_resume.run(src,out,m,off,first,limit,log,self.cancel,authorized=True)
        elif m=='extinode':
            try: inode=int(self.inode_num.get()); off=int(self.ext_offset.get())
            except ValueError: messagebox.showwarning('EXT4','Introduce el número de inodo y el offset en bytes.'); return
            if not messagebox.askyesno('Exportar inodo EXT4','Solo sobre una imagen local autorizada. Los inodos libres producen candidatos, no recuperaciones confirmadas. ¿Continuar?'): return
            func=lambda:ext_recovery.recover(src,out,inode,off,log,self.cancel)
        elif m=='sqlitelab':
            config=dict(self.installed_tools)
            func=lambda:sqlite_resume.run(src,out,config,log,self.cancel,authorized=True)
        elif m=='caseverify': func=lambda:case_verify.run(src,out,log,self.cancel)
        elif m=='ewf': func=lambda:ewf_resume.run(src,out,log,self.cancel,authorized=True,progress=lambda n,t:self.q.put(('raw_progress',(n,t))))
        elif m=='ewfverify': func=lambda:ewf.verify(src,out,log,self.cancel)
        elif m=='pipeline':
            try: cap=int(self.max_mib.get()); hits=int(self.max_hits.get()); sector=int(self.sector.get())
            except ValueError: messagebox.showwarning('Límites','Introduce números enteros.'); return
            compatible={'aleapp','exiftool'} if Path(src).is_dir() else {'tsk','photorec'}
            tools={k:v for k,v in self.pipeline_tools.items() if k in compatible}
            if tools and not messagebox.askyesno('Motores externos','Se ejecutarán los motores seleccionados sobre una copia de trabajo autorizada. ¿Continuar?'): return
            func=lambda:pipeline.run(src,out,log,self.cancel,tools,True,cap,hits,sector)
        elif m=='sparse': func=lambda:sparse.expand(src,out,log,self.cancel)
        elif m=='ranges':
            path=self.ranges.get().strip()
            if not path: messagebox.showwarning('Rangos','Selecciona el TXT de rangos.'); return
            def func():
                with open(path,encoding='utf-8-sig') as f: text=f.read(1024*1024+1)
                if len(text)>1024*1024: raise ValueError('Archivo de rangos demasiado grande')
                return recovery.reconstruct(src,out,recovery.ranges_parse(text),log,self.cancel)
        elif m=='media':
            program=self.program.get().strip() or 'ffprobe'
            if not messagebox.askyesno('Motor externo','Usa ffprobe de una fuente confiable y una copia de trabajo en un entorno aislado. ¿Continuar?'): return
            func=lambda:recovery.probe_media(src,out,program,log,self.cancel)
        elif m=='folder': func=lambda:engine.inventory(src,out,sql,log,self.cancel)
        elif m=='catalog': func=lambda:advanced.catalog(src,out,log,self.cancel)
        elif m in ('inspect','external'):
            tool=self.tool.get(); program=self.program.get().strip()
            try: sector=int(self.sector.get()) if m=='inspect' or tool=='tsk' else 512; offset=int(self.offset.get()) if m=='external' and tool=='tsk' else 0
            except ValueError: messagebox.showwarning('Parámetros','Sector y offset deben ser números enteros.'); return
            if m=='inspect': func=lambda:advanced.inspect_image(src,out,log,self.cancel,sector)
            else:
                if not program: messagebox.showwarning('Motor externo','Selecciona el ejecutable instalado desde la fuente oficial.'); return
                if not messagebox.askyesno('Motor externo','Ejecuta únicamente herramientas confiables sobre una copia de trabajo ya preservada. ¿Continuar?'): return
                func=lambda:advanced.run_external(tool,program,src,out,log,self.cancel,offset,sector)
        else: func=lambda:engine.adb_copy(adb,serial,out,log,self.cancel)
        project=self.project
        try:
            settings={'mode':m,'kind':kind if m in ('profiles','usbresume') else m,'profile':profile if m in ('profiles','usbresume') else None,'parts':list(self.parts) if m=='split' or (m=='profiles' and kind=='split') else [],'cap':self.max_mib.get(),'hits':self.max_hits.get()}
            if m in ('extscan','f2fsscan'):settings.update(offset=off,first=first,limit=limit)
            origin=(device['serial'] if m in ('profiles','auto','usbresume') and isinstance(device,dict) else serial if m=='adb' else src)
            project_tools.metadata_snapshot(project)
            if m=='usbresume' and self.resume_run_id:
                rid=self.resume_run_id;previous=next(r for r in project.runs() if r['id']==rid);old=json.loads(previous['settings'])
                if previous['source']!=origin or previous['profile']!=profile or old['kind']!=kind:raise ValueError('El origen o paquete no coincide con la operación anterior.')
                outpath=project.resume_acquisition(rid)
            elif m in ('raw','split','profiles','ewf','extscan','f2fsscan','sqlitelab') and self.resume_run_id:
                rid=self.resume_run_id;previous=next(r for r in project.runs() if r['id']==rid);old=json.loads(previous['settings'])
                if previous['mode']!=m or previous['source']!=origin or any(old.get(k)!=settings.get(k) for k in ('parts','cap','hits','profile','kind','offset','first','limit')):raise ValueError('Origen, partes o parámetros no coinciden con el escaneo anterior.')
                outpath=project.resume_scan(rid)
            else:rid,outpath=project.begin(m,profile if m in ('profiles','usbresume') else None,origin,settings)
            out=str(outpath);self.resume_run_id=None
        except Exception as exc: messagebox.showerror('Proyecto',str(exc));return
        def project_log(text):
            self.q.put(('log',text));project.log(rid,text)
        def job():
            try:return project.finish(rid,func())
            except BaseException as exc:project.fail(rid,exc);raise
        self.launch(job)
        if m in ('auto','profiles','usbresume','raw','split'): self.authorized.set(False)
    def poll(self):
        try:
            while True:
                typ,msg=self.q.get_nowait()
                if typ=='log': self.append(msg); continue
                if typ=='acq_progress':
                    n,t,b,tb=msg;self.progress.stop();self.progress.configure(mode='determinate',maximum=max(t,1),value=n);self.status.configure(text=f'Archivos verificados: {n:,}/{t:,}  |  {b/2**20:.1f}/{tb/2**20:.1f} MiB');continue
                if typ=='raw_progress':
                    n,t=msg;self.progress.stop();self.progress.configure(mode='determinate',maximum=max(t,1),value=n);self.status.configure(text=f'Escaneo: {n/2**20:.1f}/{t/2**20:.1f} MiB');continue
                if typ=='auto_devices': self.update_devices(msg); continue
                self.busy=False; self.operation_metric.set('Error' if typ=='error' else 'Terminada'); self.device_select.configure(state='readonly'); self.progress.stop(); self.progress.configure(mode='determinate',maximum=100,value=0); self.startb.configure(state='normal'); self.detect.configure(state='normal'); self.stopb.configure(state='disabled'); self.status.configure(text='Operación terminada. Consulta el registro y caso.json.');self.update_mode()
                if typ=='error': self.append('ERROR: '+msg); self.status.configure(text='Error. Consulta el registro.'); messagebox.showerror('Error',msg)
                elif typ=='capabilities':
                    self.authorized.set(False);self.status.configure(text='Diagnóstico completado.');self.append(json.dumps(msg,ensure_ascii=False,indent=2));w=tk.Toplevel(self);w.title('Capacidades del teléfono');w.geometry('700x520');t=tk.Text(w,wrap='word');t.pack(fill='both',expand=True);t.insert('1.0',json.dumps(msg,ensure_ascii=False,indent=2));t.configure(state='disabled')
                    def save_report(report=msg):
                        path=filedialog.asksaveasfilename(parent=w,defaultextension='.json',filetypes=[('JSON','*.json')]);
                        if path:
                            try:
                                with open(path,'x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
                            except OSError as exc:messagebox.showerror('Informe',str(exc),parent=w)
                    ttk.Button(w,text='Guardar informe',command=save_report).pack(pady=8)
                    ttk.Button(w,text='Prueba USB con archivo sintético',command=lambda:(w.destroy(),self.usb_fixture_test())).pack(pady=4)
                elif typ=='usb_validation':
                    self.append(json.dumps(msg,ensure_ascii=False,indent=2));messagebox.showinfo('Prueba USB',json.dumps(msg,ensure_ascii=False,indent=2))
                elif typ=='done':
                    self.last=Path(msg); self.openb.configure(state='normal'); self.append('Resultados internos: '+str(msg))
                    try:
                        state=json.loads((self.last/'caso.json').read_text(encoding='utf-8'))['estado'];self.append('Estado: '+state);self.operation_metric.set(state);self.status.configure(text='Estado: '+state+' | Revisa el catálogo del proyecto.')
                    except (OSError,ValueError,KeyError) as exc:self.append('Informe no disponible: '+str(exc))
                else:
                    self.append(msg); devices=[line.split()[0] for line in msg.splitlines() if len(line.split())>1 and line.split()[1]=='device']
                    if len(devices)==1: self.serial.set(devices[0])
                    elif len(devices)>1: self.append('Hay varios equipos. Introduce la serie del dispositivo autorizado.')
        except queue.Empty: pass
        self.after(100,self.poll)
    def hex_view(self):
        path=filedialog.askopenfilename(title='Archivo de evidencia o candidato')
        if not path: return
        win=tk.Toplevel(self); win.title('Visor hexadecimal (solo lectura)'); win.geometry('850x530')
        bar=ttk.Frame(win,padding=8); bar.pack(fill='x'); ttk.Label(bar,text='Offset decimal o 0x hexadecimal').pack(side='left'); offset=tk.StringVar(value='0'); ttk.Entry(bar,textvariable=offset,width=20).pack(side='left',padx=8)
        display=tk.Text(win,font=('Consolas',10),wrap='none',state='disabled'); display.pack(fill='both',expand=True)
        def read():
            try:
                value=offset.get().strip(); pos=int(value,16 if value.lower().startswith('0x') else 10)
                if pos<0 or pos>=Path(path).stat().st_size: raise ValueError('Offset fuera del archivo')
                with open(path,'rb') as f: f.seek(pos); data=f.read(4096)
                lines=[]
                for i in range(0,len(data),16):
                    b=data[i:i+16]; lines.append(f'{pos+i:016x}  {b.hex(" "):<47}  '+''.join(chr(x) if 32<=x<127 else '.' for x in b))
                display.configure(state='normal'); display.delete('1.0','end'); display.insert('end','\n'.join(lines)); display.configure(state='disabled')
            except (OSError,ValueError) as exc: messagebox.showerror('Visor',str(exc),parent=win)
        ttk.Button(bar,text='Leer 4 KiB',command=read).pack(side='left'); read()
    def report_view(self):
        path=filedialog.askopenfilename(title='Selecciona un reporte de texto (solo lectura)',initialdir=str(self.last or Path.home()),filetypes=[('Reportes','*.json *.jsonl *.csv *.txt *.log'),('Todos','*')])
        if not path: return
        if Path(path).suffix.lower() not in ('.json','.jsonl','.csv','.txt','.log'):
            messagebox.showwarning('Reporte','Selecciona un reporte de texto, no un ejecutable ni archivo multimedia.'); return
        try:
            with open(path,'rb') as f: data=f.read(512*1024+1)
        except OSError as exc: messagebox.showerror('Reporte',str(exc)); return
        truncated=len(data)>512*1024
        win=tk.Toplevel(self); win.title('Reporte de texto | '+Path(path).name); win.geometry('850x540')
        ttk.Label(win,text='Vista previa local: primeros 512 KiB. '+('Reporte truncado en el visor.' if truncated else 'Reporte completo.'),wraplength=780).pack(anchor='w',padx=10,pady=6)
        frame=ttk.Frame(win); frame.pack(fill='both',expand=True); display=tk.Text(frame,wrap='none',font=('Consolas',10)); bar=ttk.Scrollbar(frame,command=display.yview); horizontal=ttk.Scrollbar(win,orient='horizontal',command=display.xview); display.configure(yscrollcommand=bar.set,xscrollcommand=horizontal.set); bar.pack(side='right',fill='y'); display.pack(side='left',fill='both',expand=True); horizontal.pack(fill='x')
        display.insert('1.0',data[:512*1024].decode('utf-8-sig',errors='replace').replace('\x00','␀')); display.configure(state='disabled')
    def can_switch(self):
        if self.busy or (self.project_browser and self.project_browser.winfo_exists() and self.project_browser.working):
            messagebox.showwarning('Proyecto','Termina la operación activa antes de cambiar de proyecto.');return False
        return True
    def activate_project(self,p):
        if self.project_browser and self.project_browser.winfo_exists():self.project_browser.close()
        if self.project:self.project.close()
        self.project=p; self.resume_run_id=None; self.last=None;self.output.set(str(p.root));self.case_metric.set(p.info['name'][:25]);self.project_label.configure(text=p.file.name);self.authorized.set(False);self.openb.configure(state='normal');self.append('Proyecto abierto: '+str(p.file))
        try:project_tools.remember(p)
        except OSError as exc:self.append('No se pudo guardar el acceso reciente: '+str(exc))
        interrupted=sum(r['state']=='interrumpido' for r in p.runs())
        if interrupted:self.append(f'{interrupted} operación(es) interrumpida(s). Consulta Proyectos → Operaciones para reanudar una adquisición compatible.')
    def new_project(self):
        if not self.can_switch():return
        w=tk.Toplevel(self);w.title('AFS | Nuevo proyecto');w.geometry('670x400');w.transient(self);w.grab_set();f=ttk.Frame(w,padding=24);f.pack(fill='both',expand=True);f.columnconfigure(0,weight=1)
        ttk.Label(f,text='Crear proyecto',style='Section.TLabel').grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,14))
        name=tk.StringVar();dest=tk.StringVar(value=str(Path.home()));desc=tk.StringVar()
        ttk.Label(f,text='Nombre del proyecto').grid(row=1,column=0,sticky='w');e=ttk.Entry(f,textvariable=name);e.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(3,14));e.focus_set()
        ttk.Label(f,text='Ubicación de almacenamiento').grid(row=3,column=0,sticky='w');ttk.Entry(f,textvariable=dest).grid(row=4,column=0,sticky='ew',pady=(3,14));
        def choose():
            folder=filedialog.askdirectory(parent=w,title='Selecciona la ubicación');
            if folder:dest.set(folder)
        ttk.Button(f,text='Examinar',command=choose).grid(row=4,column=1,padx=(8,0),pady=(3,14));ttk.Label(f,text='Descripción (opcional)').grid(row=5,column=0,sticky='w');ttk.Entry(f,textvariable=desc).grid(row=6,column=0,columnspan=2,sticky='ew',pady=(3,12));ttk.Label(f,text='AFS creará una carpeta del proyecto y su archivo .afsproj.',style='Sub.TLabel').grid(row=7,column=0,columnspan=2,sticky='w',pady=8)
        def create():
            try:
                if not dest.get().strip() or not Path(dest.get()).is_dir():raise ValueError('Selecciona una carpeta existente para el proyecto.')
                p=projects.Project.create(dest.get(),name.get(),desc.get());self.activate_project(p);w.destroy()
            except Exception as exc:messagebox.showerror('Proyecto',str(exc),parent=w)
        ttk.Button(f,text='Crear proyecto',style='Accent.TButton',command=create).grid(row=8,column=0,sticky='e',pady=(16,0));ttk.Button(f,text='Cancelar',command=w.destroy).grid(row=8,column=1,padx=(8,0),pady=(16,0))
    def load_project(self,path=None):
        if not self.can_switch():return
        path=path or filedialog.askopenfilename(parent=self,title='Abrir proyecto',filetypes=[('Proyecto AFS','*.afsproj')])
        if not path:return
        if self.project and Path(path).resolve()==self.project.file.resolve():return
        try:self.activate_project(projects.Project(path))
        except Exception as exc:messagebox.showerror('Proyecto',str(exc))
    def project_view(self):
        if not self.project:messagebox.showwarning('Proyecto','Crea o abre un proyecto.');return
        if self.busy:messagebox.showwarning('Proyecto','Espera a que termine o cancela la operación.');return
        if self.project_browser and self.project_browser.winfo_exists():self.project_browser.lift();self.project_browser.reset();return
        self.project_browser=project_ui.Browser(self,self.project,dict(self.installed_tools))
    def restore_run(self,r):
        if self.busy:return
        settings=json.loads(r['settings']);self.mode.set('profiles');self.navlist.selection_clear(0,'end');self.navlist.selection_set(0);self.profile_choice.set(r['profile']);self.profile_source.set(next(k for k,v in self.profile_types.items() if v==settings['kind']));self.parts=settings.get('parts',[]);self.source.set(' | '.join(self.parts) if settings['kind']=='split' else '' if settings['kind']=='usb' else r['source']);self.max_mib.set(settings.get('cap','64'));self.max_hits.set(settings.get('hits','10000'));self.authorized.set(False);self.update_mode();self.append('Parámetros restaurados. Vuelve a confirmar el origen y autorización; se inicia una nueva operación, no se continúa un offset anterior.')
    def open_case(self): self.project_view()
    def update_program(self):
        if not self.can_switch():return
        if getattr(sys,'frozen',False):
            import runtime_update_ui
            runtime_update_ui.open_center(self);return
        if not messagebox.askyesno('Actualizaciones','AFS cerrará el proyecto y el programa para abrir el centro de actualizaciones. Puedes actualizar o restaurar la versión anterior. ¿Continuar?',parent=self):return
        try:
            root=Path(__file__).resolve().parent
            helper=Path(tempfile.mkdtemp(prefix='afs_updater_'))
            for n in ('updater.py','update_ui.py'):shutil.copy2(root/n,helper/n)
            self.update_request=(helper,root)
            self.close()
        except Exception as exc:messagebox.showerror('Actualizaciones',str(exc),parent=self)
    def startup(self):
        self.manage_projects()
    def close(self):
        if getattr(self,'runtime_update_busy',False):
            if not messagebox.askyesno('Actualización en curso','Se está preparando una versión. ¿Cerrar sin aplicar esta actualización?'):return
        if self.busy:
            if messagebox.askyesno('Operación activa','Solicitar cancelación. La ventana permanecerá abierta hasta que termine la operación.'): self.cancel.set()
            return
        if not self.can_switch():return
        if self.project_browser and self.project_browser.winfo_exists():self.project_browser.close()
        if self.project:self.project.close()
        if getattr(self,'runtime_pending',None) and not getattr(self,'runtime_restart',None):
            import runtime_update as R, release_identity as I
            try:
                root=R.layout()
                if root and R.auto_enabled(root):R.activate(root,self.runtime_pending,I.PUBLIC_KEY,I.REPOSITORY)
            except Exception as exc:messagebox.showerror('Actualización no aplicada',str(exc),parent=self)
        self.destroy()

if __name__=='__main__':
    if getattr(sys,'frozen',False):
        if sys.stdout is None or sys.stderr is None:
            logs=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'AFS-Logs';logs.mkdir(parents=True,exist_ok=True)
            startup_log=tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=logs,prefix='exe-',suffix='.txt',delete=False)
            sys.stdout=sys.stderr=startup_log
        import runtime_update as R, release_identity as I
        root=R.layout()
        if root and '--release-check' not in sys.argv[1:]:
            try:
                current=R.state(root);folder=Path(sys.executable).resolve().parent
                if folder!=R.runtime(root,current['active']).resolve() or R.validate_runtime(folder,I.PUBLIC_KEY,I.REPOSITORY)['version']!=current['active']:raise ValueError('El runtime no es la versión activa verificada. Usa el acceso directo de AFS.')
            except Exception as exc:
                d=tk.Tk();d.withdraw();messagebox.showerror('Arranque seguro',str(exc),parent=d);d.destroy();raise SystemExit(1)
    if sys.argv[1:]==['--dependencias']:
        from setup_gui import Setup
        Setup().mainloop()
        raise SystemExit(0)
    if len(sys.argv)>1 and not (len(sys.argv)==2 and sys.argv[1].lower().endswith(projects.EXT)):
        import release_check
        raise SystemExit(release_check.main(sys.argv[1:]))
    root=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
    request=None
    restart=None
    if getattr(sys,'frozen',False):
        import runtime_update
        root=runtime_update.layout() or root
    try:
        with updater.program_lock(root):
            if updater.pending(root):raise RuntimeError('Actualización interrumpida. Abre el actualizador externo y elige Restaurar versión anterior.')
            window=App(); window.after_idle(lambda:window.load_project(sys.argv[1]) if len(sys.argv)==2 else window.startup())
            if getattr(sys,'frozen',False):
                import runtime_update_ui
                window.after(2500,lambda:runtime_update_ui.automatic(window))
            window.mainloop()
            request=getattr(window,'update_request',None)
            restart=getattr(window,'runtime_restart',None)
    except Exception as exc:
        import traceback; traceback.print_exc()
        dialog=tk.Tk();dialog.withdraw();messagebox.showerror('Android Forensic Suite',str(exc),parent=dialog);dialog.destroy()
        raise SystemExit(1)
    if restart:
        subprocess.Popen([str(restart)],cwd=restart.parent,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'})
    if request:
        helper,target=request
        subprocess.Popen([sys.executable,str(helper/'update_ui.py'),'--target',str(target)],cwd=helper)
