"""Dark multimedia browser. Decoding is explicit, on a worker, and bounded."""
import queue, threading, tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
import evidence, multimedia, theme, video_lab, frame_lab, thumbnail_grid

class Gallery(tk.Toplevel):
    def __init__(self,parent,root,config):
        super().__init__(parent); self.root=Path(root); self.config=dict(config); self.title('AFS | Laboratorio multimedia'); self.geometry('1040x660'); self.minsize(760,520); self.configure(background=theme.BG)
        self.q=queue.Queue(); self.cancel=threading.Event(); self.busy=False; self.frames=[]; self.index=0; self.playing=False; self.proc=None; self.generation=0
        self.protocol('WM_DELETE_WINDOW',self.close)
        top=ttk.Frame(self,padding=14); top.pack(fill='x'); ttk.Label(top,text='AFS / EVIDENCIA MULTIMEDIA',style='Kicker.TLabel').pack(anchor='w'); ttk.Label(top,text='Galería de recuperación',style='Title.TLabel').pack(anchor='w'); ttk.Label(top,text='Vista local • Los originales permanecen intactos • Candidatos no equivalen a archivos borrados',style='Sub.TLabel').pack(anchor='w')
        body=ttk.Frame(self,padding=(14,0,14,12)); body.pack(fill='both',expand=True)
        left=ttk.Frame(body,style='Panel.TFrame',padding=10); left.pack(side='left',fill='both',expand=True,padx=(0,12)); right=ttk.Frame(body,style='Panel.TFrame',padding=12); right.pack(side='right',fill='both',expand=True)
        self.query=tk.StringVar(); self.kind=tk.StringVar(value='todos'); tools=ttk.Frame(left,style='Panel.TFrame'); tools.pack(fill='x'); ttk.Entry(tools,textvariable=self.query,width=18).pack(side='left',fill='x',expand=True); ttk.Combobox(tools,textvariable=self.kind,values=('todos','video','imagen'),state='readonly',width=8).pack(side='left',padx=4); ttk.Button(tools,text='Filtrar',command=self.reset).pack(side='left')
        self.tree=ttk.Treeview(left,columns=('tipo','archivo'),show='headings',selectmode='browse'); self.tree.heading('tipo',text='Tipo'); self.tree.heading('archivo',text='Archivo'); self.tree.column('tipo',width=65,stretch=False); self.tree.column('archivo',width=230); self.tree.pack(fill='both',expand=True,pady=8); self.tree.bind('<<TreeviewSelect>>',self.changed)
        self.summary=tk.StringVar(value=''); ttk.Label(left,textvariable=self.summary,style='MutedPanel.TLabel').pack(anchor='w'); nav=ttk.Frame(left,style='Panel.TFrame'); nav.pack(fill='x'); ttk.Button(nav,text='Miniaturas',style='Accent.TButton',command=self.grid_view).pack(side='left'); ttk.Button(nav,text='Siguiente página',command=self.page).pack(side='right')
        self.name=tk.StringVar(value='Selecciona un archivo'); ttk.Label(right,textvariable=self.name,style='Panel.TLabel',wraplength=480).pack(anchor='w'); self.canvas=tk.Label(right,text='SIN VISTA PREVIA',bg='#070c15',fg=theme.MUTED,width=42,height=15); self.canvas.pack(fill='both',expand=True,pady=8)
        row=ttk.Frame(right,style='Panel.TFrame'); row.pack(fill='x'); self.seconds=tk.StringVar(value='0'); ttk.Label(row,text='Segundo',style='Panel.TLabel').pack(side='left'); ttk.Entry(row,textvariable=self.seconds,width=8).pack(side='left',padx=5); self.thumb=ttk.Button(row,text='Vista previa',style='Accent.TButton',command=lambda:self.decode(False)); self.thumb.pack(side='left',padx=4); self.clip=ttk.Button(row,text='Clip 8 s',command=lambda:self.decode(True)); self.clip.pack(side='left')
        row=ttk.Frame(right,style='Panel.TFrame'); row.pack(fill='x',pady=8); ttk.Button(row,text='Reproducir / pausa',command=self.toggle).pack(side='left'); ttk.Button(row,text='Video completo (FFplay)',command=self.full).pack(side='left',padx=5); ttk.Button(row,text='Detener',command=self.stop).pack(side='right'); self.status=tk.StringVar(value='La vista interna de video no tiene audio.'); ttk.Label(right,textvariable=self.status,style='MutedPanel.TLabel',wraplength=480).pack(anchor='w'); lab=ttk.Frame(right,style='Panel.TFrame'); lab.pack(fill='x',pady=(5,0)); ttk.Button(lab,text='Diagnóstico',command=lambda:self.lab('diagnose')).pack(side='left'); ttk.Button(lab,text='Reparación automática',command=lambda:self.lab('auto')).pack(side='left',padx=4); ttk.Button(lab,text='Extraer audio',command=lambda:self.lab('audio')).pack(side='left'); ttk.Button(right,text='Recodificar video legible (MKV)',command=lambda:self.lab('transcode')).pack(anchor='w',pady=(5,0)); ttk.Button(right,text='Rescatar fotogramas (PNG)',command=lambda:self.lab('frames')).pack(anchor='w',pady=(5,0)); self.after(100,self.poll); self.reset()
    def reset(self):
        self.iterator=iter(evidence.iter_files(self.root)); self.total=0; self.page()
    def page(self):
        self.tree.delete(*self.tree.get_children()); self.current={}; found=0; done=False
        try:
            for _ in range(5000):
                item=next(self.iterator,None)
                if item is None: done=True; break
                rel,size,kind=item
                if kind not in ('imagen','video') or self.kind.get() not in ('todos',kind) or self.query.get().casefold() not in rel.casefold(): continue
                k=self.tree.insert('','end',values=(kind,rel)); self.current[k]=(rel,kind); found+=1
                if found==150: break
            self.total+=found; self.summary.set(f'{found} en página • {self.total} encontrados'+(' • Fin' if done else ''))
        except Exception as exc:self.summary.set(str(exc))
    def grid_view(self):
        if not self.current:return
        try:import PIL
        except ImportError:self.status.set('Instala Pillow desde el centro de dependencias.'); return
        if not messagebox.askyesno('Miniaturas','Decodificar hasta 12 archivos por página. Usa herramientas actualizadas y un entorno aislado. ¿Continuar?',parent=self):return
        thumbnail_grid.Grid(self,self.root,self.config,[(k,rel,kind) for k,(rel,kind) in self.current.items()],self.pick_grid)
    def pick_grid(self,key):
        if self.tree.exists(key):self.tree.selection_set(key); self.tree.see(key); self.changed()
    def chosen(self):
        sel=self.tree.selection(); return self.current.get(sel[0]) if sel else None
    def changed(self,_=None):
        self.stop(); self.frames=[]; self.canvas.configure(image='',text='VISTA PREVIA DISPONIBLE'); self.canvas.image=None
        item=self.chosen(); self.name.set(item[0] if item else 'Selecciona un archivo')
    def stop(self):
        self.playing=False; self.generation+=1; self.cancel.set()
        if self.proc and self.proc.poll() is None:
            try:self.proc.terminate()
            except OSError:pass
        self.proc=None
    def decode(self,clip):
        item=self.chosen()
        if not item or self.busy:return
        if not messagebox.askyesno('Decodificación local','Decodificar una copia puede implicar riesgos si el archivo está dañado o es hostil. Usa herramientas actualizadas y un entorno aislado. ¿Continuar?',parent=self):return
        self.stop(); self.cancel=threading.Event(); token=self.generation; cancel=self.cancel; self.busy=True; self.status.set('Decodificando…'); start=self.seconds.get(); rel,kind=item
        def work():
            try:
                if kind=='imagen':
                    im,w,h=evidence.pillow_preview(self.root,rel); result=('image',im,f'{w} × {h} px')
                else:result=('frames',multimedia.frames(self.root,rel,multimedia.executable(self.config),start,clip,cancel),'Clip sin audio' if clip else 'Fotograma decodificado')
                self.q.put((token,result))
            except Exception as exc:self.q.put((token,('error',str(exc),'')))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                token,(kind,value,msg)=self.q.get_nowait(); self.busy=False
                if token!=self.generation:continue
                if kind=='error':self.status.set(value); continue
                if kind=='report':self.status.set(msg); self.report(value); continue
                if kind=='image':
                    from PIL import ImageTk
                    photo=ImageTk.PhotoImage(value,master=self); self.canvas.configure(image=photo,text=''); self.canvas.image=photo; self.frames=[]
                else:self.frames=value; self.index=0; self.show_frame(); self.playing=len(value)>1; self.tick(token) if self.playing else None
                self.status.set(msg)
        except queue.Empty:pass
        if self.proc is not None:
            rc=self.proc.poll()
            if rc is not None:
                self.proc=None
                self.status.set('FFplay finalizado.' if rc==0 else f'FFplay terminó con código {rc}.')
        self.after(100,self.poll)
    def show_frame(self):
        if self.frames:
            photo=tk.PhotoImage(master=self,data=self.frames[self.index],format='PPM'); self.canvas.configure(image=photo,text=''); self.canvas.image=photo
    def tick(self,token):
        if self.playing and token==self.generation and self.frames:
            self.index=(self.index+1)%len(self.frames); self.show_frame(); self.after(1000//multimedia.FPS,lambda:self.tick(token))
    def toggle(self):
        if not self.frames:return
        self.playing=not self.playing; self.generation+=1
        if self.playing:self.tick(self.generation)
    def full(self):
        item=self.chosen()
        if not item or item[1]!='video':return
        if not messagebox.askyesno('FFplay','Abrir el video local con el reproductor FFplay instalado. ¿Continuar?',parent=self):return
        try:
            self.stop(); self.proc=multimedia.playback(self.root,item[0],multimedia.executable(self.config,'ffplay')); self.status.set('FFplay abierto en ventana independiente.');
        except Exception as exc:self.status.set(str(exc))
    def lab(self,operation):
        item=self.chosen()
        if self.busy or not item or item[1]!='video':return
        if not messagebox.askyesno('Laboratorio multimedia','Analizar solo una copia autorizada. Usa decodificadores actualizados en un entorno aislado. Los derivados no sustituyen el original. ¿Continuar?',parent=self):return
        output=None
        if operation!='diagnose':
            output=filedialog.askdirectory(parent=self,title='Carpeta de salida separada del origen')
            if not output:return
        self.stop(); self.cancel=threading.Event(); cancel=self.cancel; token=self.generation; self.busy=True; self.status.set('Procesando video; Detener cancela…'); rel=item[0]; start=self.seconds.get()
        def work():
            try:
                if operation=='diagnose': data=video_lab.diagnose(self.root,rel,self.config,cancel); msg='Diagnóstico terminado.'
                else:
                    if operation=='frames':case,data=frame_lab.extract(self.root,rel,output,self.config,start=start,cancel=cancel)
                    elif operation=='auto':case,data=video_lab.repair_auto(self.root,rel,output,self.config,cancel)
                    else:case,data=video_lab.derive(self.root,rel,output,self.config,operation,cancel)
                    data['carpeta_resultado']=str(case); msg=data['estado']
                self.q.put((token,('report',data,msg)))
            except Exception as exc:self.q.put((token,('error',str(exc),'')))
        threading.Thread(target=work,daemon=True).start()
    def report(self,data):
        import json
        win=tk.Toplevel(self); win.title('AFS | Informe multimedia'); win.geometry('720x480'); win.configure(background=theme.BG)
        ttk.Label(win,text='Informe de laboratorio',style='Title.TLabel').pack(anchor='w',padx=12,pady=10)
        t=theme.log_widget(win,wrap='word'); t.pack(fill='both',expand=True,padx=12,pady=(0,12)); t.insert('1.0',json.dumps(data,indent=2,ensure_ascii=False)); t.configure(state='disabled')
    def close(self):self.stop(); self.destroy()
