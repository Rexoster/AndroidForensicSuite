"""Project startup and selective evidence review, using the existing desktop theme."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
import threading, queue, json
import theme, projects, evidence, multimedia, engine as E

class Browser(tk.Toplevel):
    def __init__(self,parent,project,config):
        super().__init__(parent); self.project=project; self.config=config; self.title('AFS | Revisión y exportación selectiva'); self.geometry('1160x720'); self.minsize(900,570); self.offset=0; self.rows={}; self.jobs=queue.Queue(); self.token=0; self.working=False; self.playing=False; self.frames=[]; self.cancel=threading.Event(); self.protocol('WM_DELETE_WINDOW',self.close)
        outer=ttk.Frame(self,padding=14);outer.pack(fill='both',expand=True)
        ttk.Label(outer,text='CATÁLOGO  /  EVIDENCIA',style='Kicker.TLabel').pack(anchor='w');ttk.Label(outer,text=project.info['name'],style='Title.TLabel').pack(anchor='w')
        ttk.Label(outer,text='Previsualiza y selecciona. Nada se publica en Exportaciones hasta que lo autorices.',style='Sub.TLabel').pack(anchor='w',pady=(0,8))
        bar=ttk.Frame(outer);bar.pack(fill='x');self.category=tk.StringVar(value='todos');self.query=tk.StringVar(); self.extension=tk.StringVar(value=''); self.export_root=tk.StringVar(value=str(project.root/'Exportaciones')); self.status=tk.StringVar(value='Listo')
        ttk.Label(bar,text='Tipo').pack(side='left'); ttk.Combobox(bar,textvariable=self.category,values=('todos',*projects.CATS),state='readonly',width=17).pack(side='left',padx=5); ttk.Entry(bar,textvariable=self.query,width=22).pack(side='left',padx=5);ttk.Label(bar,text='Ext.').pack(side='left');ttk.Combobox(bar,textvariable=self.extension,values=('','jpg','png','gif','webp','mp4','avi','mkv','webm','wav','pdf','zip','sqlite','db'),width=8).pack(side='left',padx=3);ttk.Button(bar,text='Buscar / actualizar',command=self.reset).pack(side='left');ttk.Button(bar,text='Historial',command=self.history).pack(side='right')
        split=ttk.Panedwindow(outer,orient='horizontal');split.pack(fill='both',expand=True,pady=8); left=ttk.Frame(split,padding=3);right=ttk.Frame(split,style='Panel.TFrame',padding=12);split.add(left,weight=3);split.add(right,weight=2)
        treebox=ttk.Frame(left);treebox.pack(fill='both',expand=True);self.tree=ttk.Treeview(treebox,columns=('name','cat','size','method','exported'),show='headings',selectmode='extended');sb=ttk.Scrollbar(treebox,command=self.tree.yview);self.tree.configure(yscrollcommand=sb.set);self.tree.pack(side='left',fill='both',expand=True);sb.pack(side='right',fill='y')
        for col,title,w in [('name','Archivo',156),('cat','Tipo',70),('size','Bytes',65),('method','Procedencia',105),('exported','Exp.',42)]:self.tree.heading(col,text=title);self.tree.column(col,width=w,minwidth=40,stretch=col in ('name','method'))
        self.tree.bind('<<TreeviewSelect>>',self.changed);self.tree.bind('<Double-1>',lambda _:self.decode(False)); nav=ttk.Frame(left);nav.pack(fill='x');ttk.Button(nav,text='Anterior',command=lambda:self.page(-200)).pack(side='left');self.page_label=ttk.Label(nav,text='');self.page_label.pack(side='left',padx=5);ttk.Button(nav,text='Siguiente',command=lambda:self.page(200)).pack(side='right')
        self.title_var=tk.StringVar(value='Selecciona un hallazgo');ttk.Label(right,textvariable=self.title_var,style='Panel.TLabel',wraplength=470).pack(anchor='w');self.preview=tk.Label(right,bg='#070c15',fg=theme.MUTED,text='VISTA PREVIA',height=12,width=30);self.preview.pack(fill='both',expand=True,pady=5)
        controls=ttk.Frame(right,style='Panel.TFrame');controls.pack(fill='x');ttk.Button(controls,text='Previsualizar',style='Accent.TButton',command=lambda:self.decode(False)).pack(side='left');ttk.Button(controls,text='Clip de video',command=lambda:self.decode(True)).pack(side='left',padx=4);ttk.Button(controls,text='Detener',command=self.stop).pack(side='left');self.details=tk.Text(right,height=6,wrap='word',bg=theme.ALT,fg=theme.TEXT,relief='flat',state='disabled');self.details.pack(fill='x',pady=6)
        dest=ttk.Frame(outer);dest.pack(fill='x');ttk.Label(dest,text='Destino de exportación').pack(side='left');ttk.Entry(dest,textvariable=self.export_root).pack(side='left',fill='x',expand=True,padx=6);ttk.Button(dest,text='Elegir',command=self.pick).pack(side='left'); self.export_button=ttk.Button(dest,text='Recuperar selección',style='Accent.TButton',command=self.export);self.export_button.pack(side='right',padx=(8,0));ttk.Label(outer,textvariable=self.status,style='Sub.TLabel',wraplength=1000).pack(anchor='w',pady=4)
        self.reset();self.after(80,self.poll)
    def close(self):
        if self.working:self.cancel.set();self.status.set('Cancelando. Cierra cuando termine.');return
        self.stop();self.destroy()
    def pick(self):
        p=filedialog.askdirectory(parent=self,initialdir=self.export_root.get());
        if p:self.export_root.set(p)
    def reset(self): self.offset=0;self.page(0)
    def page(self,delta):
        if self.working:return
        offset=max(0,self.offset+delta);rows=self.project.list_items(self.category.get(),self.query.get(),offset,200,self.extension.get())
        if not rows and delta>0:return
        self.offset=offset;self.rows={str(r['id']):r for r in rows};self.tree.delete(*self.tree.get_children())
        for i,r in self.rows.items():self.tree.insert('','end',iid=i,values=(r['name'],r['category'],f"{r['size']:,}",r['method'],r['export_count']))
        self.page_label.configure(text=f'{offset+1 if rows else 0}–{offset+len(rows)}');self.changed()
    def details_text(self,text):self.details.configure(state='normal');self.details.delete('1.0','end');self.details.insert('1.0',text);self.details.configure(state='disabled')
    def changed(self,_=None):
        self.stop()
        sel=self.tree.selection();self.preview.configure(image='',text='VISTA PREVIA');self.preview.image=None
        if not sel:self.title_var.set('Selecciona un hallazgo');self.details_text('');return
        r=self.rows[sel[0]];self.title_var.set(r['name']);self.details_text(f"{len(sel)} seleccionado(s) | {r['category']} | {r['size']:,} bytes\nOrigen: {r['origin']}\nProcedencia: {r['method']}\nSHA-256: {r['sha256']}\n{'Exportable' if r['exportable'] else 'No exportable: operación no confiable'} | Revisión: {r['preview_state']}")
    def stop(self):self.playing=False;self.token+=1;self.cancel.set()
    def decode(self,clip):
        sel=self.tree.selection()
        if len(sel)!=1 or self.working:return
        if not messagebox.askyesno('Vista previa local','Se decodificará una copia local. Utiliza herramientas actualizadas y un entorno aislado si es evidencia no confiable. ¿Continuar?',parent=self):return
        self.stop();self.cancel=threading.Event();token=self.token;cancel=self.cancel;self.working=True;self.status.set('Validando y preparando vista previa…');r=self.rows[sel[0]];project=self.project;config=self.config
        def work():
            try:
                p=project.path(r['id'])
                if E.sha256(p,cancel)!=r['sha256']:raise ValueError('El candidato cambió desde su registro.')
                rel=p.relative_to(project.work)
                if r['category']=='imagen': im,w,h=evidence.pillow_preview(project.work,rel);result=('image',im,f'{w} × {h} px | Primer fotograma')
                elif r['category']=='video':result=('frames',multimedia.frames(project.work,rel,multimedia.executable(config),0,clip,cancel),'Clip sin audio' if clip else 'Primer fotograma')
                elif p.suffix.lower() in ('.txt','.csv','.json','.log','.jsonl','.sql'):
                    with p.open('rb') as f:b=f.read(65537)
                    result=('text',b[:65536].decode('utf-8-sig',errors='replace').replace('\0','␀'),'Vista de texto acotada')
                elif r['category']=='audio' and p.suffix.lower()=='.wav':
                    import wave
                    from PIL import Image,ImageDraw
                    with wave.open(str(p),'rb') as w:
                        rate=w.getframerate();count=w.getnframes();width=w.getsampwidth();channels=w.getnchannels()
                        if not 1<=channels<=16 or width not in (1,2,3,4) or not 1<=rate<=384000:raise ValueError('PCM fuera del límite del visor.')
                        stride=channels*width;data=w.readframes(min(count,rate*10,8*1024*1024//stride))
                    im=Image.new('RGB',(440,210),'#101923');d=ImageDraw.Draw(im);d.line((0,105,440,105),fill='#52657e');n=len(data)//stride
                    if n:
                        for x in range(440):
                            a=x*n//440;b=max(a+1,(x+1)*n//440);peak=0
                            for i in range(a,min(b,n),max(1,(b-a)//64)):
                                v=int.from_bytes(data[i*stride:i*stride+width],'little',signed=width!=1);v=v-128 if width==1 else v;peak=max(peak,abs(v))
                            y=min(100,int(peak*100/(1<<(width*8-1))));d.line((x,105-y,x,105+y),fill='#42d8c4')
                    result=('image',im,f'WAV PCM | {count/rate:.2f} s | Forma de onda acotada')
                elif r['category']=='base_datos':
                    import sqlite3
                    from contextlib import closing
                    with closing(sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
                        c.execute('PRAGMA trusted_schema=OFF'); tables=c.execute("select name from sqlite_master where type='table' limit 200").fetchall()
                    result=('text','Tablas visibles (sin ejecutar consultas del archivo):\n'+'\n'.join(str(x[0])[:200] for x in tables),'Esquema SQLite de la copia, sin WAL externo')
                elif p.suffix.lower()=='.pdf':
                    import importlib
                    fitz=importlib.import_module('fitz') # optional separate installation
                    from PIL import Image
                    with fitz.open(str(p)) as doc:
                        if not doc.page_count:raise ValueError('PDF sin páginas.')
                        page=doc[0]; scale=min(1,720/max(page.rect.width,page.rect.height,1));pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False);im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples);result=('image',im,f'PDF: primera página de {doc.page_count}')
                else:result=('text','Vista de contenido no disponible para este formato. Puedes consultar los metadatos; no se ejecuta el archivo.','Formato sin decodificador interno')
                project.reviewed(r['id'],'sin_visor' if result[2]=='Formato sin decodificador interno' else 'previsualizado');self.jobs.put((token,result))
            except Exception as exc:
                if not cancel.is_set():
                    try:project.reviewed(r['id'],'no_decodificable')
                    except Exception:pass
                self.jobs.put((token,('error',str(exc),'')))
        threading.Thread(target=work,daemon=True).start()
    def export(self):
        ids=[int(i) for i in self.tree.selection()];root=self.export_root.get().strip()
        if self.working or not ids or not root:return
        if not messagebox.askyesno('Exportar selección',f'Copiar {len(ids)} hallazgo(s) al destino elegido, sin sobrescribir archivos existentes. ¿Continuar?',parent=self):return
        self.stop();self.cancel=threading.Event();token=self.token;cancel=self.cancel;self.working=True;self.status.set('Exportando y verificando…');project=self.project
        def work():
            ok=0;errors=[]
            for i in ids:
                if cancel.is_set():break
                try:project.export(i,root,cancel);ok+=1
                except Exception as exc:errors.append(f'{i}: {exc}')
            self.jobs.put((token,('export',errors,f'{ok}/{len(ids)} exportados. {len(errors)} errores.')))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                token,(kind,value,msg)=self.jobs.get_nowait();self.working=False
                if token!=self.token:self.status.set('Operación cancelada o selección cambiada.');continue
                if kind=='error':self.status.set('No se pudo previsualizar: '+value);continue
                if kind=='export':self.page(0);self.status.set(msg);self.details_text('\n'.join(value) if value else msg);continue
                if kind=='image':
                    from PIL import ImageTk
                    photo=ImageTk.PhotoImage(value,master=self);self.preview.configure(image=photo,text='');self.preview.image=photo
                elif kind=='frames':self.frames=value;self.index=0;self.playing=len(value)>1;self.tick(token)
                else:self.details_text(value)
                self.status.set(msg)
                sel=self.tree.selection()
                if len(sel)==1:
                    fresh=self.project.item(int(sel[0]));self.rows[sel[0]]=fresh
                    if kind in ('image','frames'):
                        self.details_text(f"{fresh['category']} | {fresh['size']:,} bytes\nOrigen: {fresh['origin']}\nProcedencia: {fresh['method']}\nSHA-256: {fresh['sha256']}\nRevisión: {fresh['preview_state']}")
        except queue.Empty:pass
        self.after(80,self.poll)
    def tick(self,token):
        if token!=self.token or not self.frames:return
        photo=tk.PhotoImage(master=self,data=self.frames[self.index],format='PPM');self.preview.configure(image=photo,text='');self.preview.image=photo
        if self.playing:self.index=(self.index+1)%len(self.frames);self.after(250,lambda:self.tick(token))
    def history(self):
        win=tk.Toplevel(self);win.title('Historial del proyecto');win.geometry('940x460');tree=ttk.Treeview(win,columns=('time','mode','state','event'),show='headings');tree.pack(fill='both',expand=True,padx=10,pady=10)
        for k,label,w in [('time','Inicio UTC',165),('mode','Operación',130),('state','Estado',120),('event','Último evento',430)]:tree.heading(k,text=label);tree.column(k,width=w)
        runs={r['id']:r for r in self.project.runs()}
        for r in runs.values():tree.insert('','end',iid=r['id'],values=(r['started'],r['profile'] or r['mode'],r['state'],r['error'] or r['last_event']))
        def info():
            sel=tree.selection()
            if not sel:return
            r=runs[sel[0]];messagebox.showinfo('Detalle de operación',f"Origen: {r['source']}\nEstado: {r['state']}\nResultados internos: {r['case_path'] or 'Conservados en espacio de operación'}\n{r['error'] or r['last_event']}",parent=win)
        def logs():
            sel=tree.selection()
            if not sel:return
            logwin=tk.Toplevel(win);logwin.title('Registro persistente');logwin.geometry('900x500');txt=tk.Text(logwin,bg=theme.PANEL,fg=theme.TEXT,wrap='word');txt.pack(fill='both',expand=True);txt.insert('1.0','\n'.join(f"{x['created']} | {x['message']}" for x in reversed(self.project.events(sel[0]))));txt.configure(state='disabled')
        def restore():
            sel=tree.selection()
            if not sel:return
            r=runs[sel[0]]
            if r['mode']!='profiles':messagebox.showinfo('Repetir','La restauración de parámetros está disponible para paquetes de trabajo.',parent=win);return
            self.master.restore_run(r);win.destroy();self.close()
        def acquisition():
            sel=tree.selection()
            if not sel or self.working:return
            r=runs[sel[0]]
            if r['profile']!='acquire':messagebox.showinfo('Autopsy','Selecciona una operación Solo adquisición.',parent=win);return
            if not messagebox.askyesno('Exportar adquisición','Se copiará el conjunto íntegro registrado, conservando sus nombres y estructura. Si es parcial, no equivale a una adquisición completa. ¿Continuar?',parent=win):return
            root=self.export_root.get().strip()
            if not root:return
            win.destroy();self.stop();self.cancel=threading.Event();token=self.token;cancel=self.cancel;self.working=True;self.status.set('Exportando adquisición para Autopsy…')
            def work():
                try:target=self.project.export_acquisition(r['id'],root,cancel);self.jobs.put((token,('export',[],str(target))))
                except Exception as exc:self.jobs.put((token,('error',str(exc),'')))
            threading.Thread(target=work,daemon=True).start()
        buttons=ttk.Frame(win);buttons.pack(fill='x',padx=10,pady=8);ttk.Button(buttons,text='Detalle',command=info).pack(side='left');ttk.Button(buttons,text='Registro',command=logs).pack(side='left',padx=4);ttk.Button(buttons,text='Exportar para Autopsy',command=acquisition).pack(side='left',padx=4);ttk.Button(buttons,text='Restaurar parámetros del paquete',command=restore).pack(side='right')
