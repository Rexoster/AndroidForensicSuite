"""Explicit, cancellable contact sheet for a bounded selection of local files."""
import io, queue, threading, tkinter as tk
from pathlib import Path
from tkinter import ttk
import evidence, multimedia, engine, theme

PAGE=12

def thumbnail(root, relative, kind, config, cancel=None):
    from PIL import Image
    engine.check(cancel)
    if kind=='imagen':
        image,_,_=evidence.pillow_preview(root,relative)
    elif kind=='video':
        data=multimedia.frames(root,relative,multimedia.executable(config),0,False,cancel)[0]
        with Image.open(io.BytesIO(data)) as decoded: image=decoded.convert('RGB')
    else: raise ValueError('Tipo no admitido.')
    image.thumbnail((180,100)); return image


class Grid(tk.Toplevel):
    def __init__(self,parent,root,config,items,choose):
        super().__init__(parent); self.title('AFS | Cuadrícula de evidencias'); self.geometry('860x650'); self.minsize(720,540); self.configure(bg=theme.BG)
        self.root=root; self.config=config; self.items=list(items); self.choose=choose; self.index=0; self.token=0; self.q=queue.Queue(); self.cancel=threading.Event(); self.active=False; self.closed=False
        self.protocol('WM_DELETE_WINDOW',self.close)
        header=ttk.Frame(self,padding=16); header.pack(fill='x'); ttk.Label(header,text='AFS  /  INSPECCIÓN VISUAL',style='Kicker.TLabel').pack(anchor='w'); ttk.Label(header,text='Cuadrícula multimedia',style='Title.TLabel').pack(anchor='w'); ttk.Label(header,text='Miniaturas derivadas • Decodificación local • Haz clic para abrir un archivo',style='Sub.TLabel').pack(anchor='w')
        self.body=ttk.Frame(self,padding=(12,0,12,0)); self.body.pack(fill='both',expand=True)
        footer=ttk.Frame(self,padding=12); footer.pack(fill='x'); self.label=tk.StringVar(); ttk.Label(footer,textvariable=self.label).pack(side='left'); self.prev=ttk.Button(footer,text='Anterior',command=lambda:self.move(-1)); self.prev.pack(side='right',padx=4); self.next=ttk.Button(footer,text='Siguiente',command=lambda:self.move(1)); self.next.pack(side='right'); ttk.Button(footer,text='Cancelar carga',command=self.cancel_load).pack(side='right',padx=6)
        self.render(); self.after(100,self.poll)
    def render(self):
        for child in self.body.winfo_children(): child.destroy()
        self.widgets=[]; batch=self.items[self.index:self.index+PAGE]; self.token+=1; token=self.token; self.cancel=threading.Event(); flag=self.cancel; self.active=True
        self.prev.state(['disabled']); self.next.state(['disabled']); self.label.set(f'Cargando {self.index+1 if batch else 0}–{self.index+len(batch)} de {len(self.items)}')
        for i in range(4): self.body.columnconfigure(i,weight=1,uniform='tile')
        for i in range(3): self.body.rowconfigure(i,weight=1,uniform='tile')
        for i,(key,rel,kind) in enumerate(batch):
            panel=ttk.Frame(self.body,style='Panel.TFrame',padding=6); panel.grid(row=i//4,column=i%4,sticky='nsew',padx=4,pady=4)
            image=tk.Label(panel,text='Cargando…',bg='#070c15',fg=theme.MUTED); image.pack(fill='both',expand=True)
            ttk.Label(panel,text=kind.upper(),style='MutedPanel.TLabel').pack(anchor='w'); name=Path(rel).name; ttk.Button(panel,text=name if len(name)<=21 else name[:18]+'…',style='Compact.TButton',command=lambda k=key:self.select(k)).pack(fill='x'); image.bind('<Button-1>',lambda _,k=key:self.select(k)); self.widgets.append(image)
        def work():
            try:
                for i,(_,rel,kind) in enumerate(batch):
                    if flag.is_set():break
                    try: result=thumbnail(self.root,rel,kind,self.config,flag); msg=''
                    except Exception as exc: result=None; msg=str(exc)
                    self.q.put((token,i,result,msg))
            finally:self.q.put((token,-1,None,''))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        from PIL import ImageTk
        try:
            while True:
                token,i,result,msg=self.q.get_nowait()
                if token!=self.token:continue
                if i==-1:
                    self.active=False; self.label.set(f'{self.index+1 if self.items else 0}–{min(self.index+PAGE,len(self.items))} de {len(self.items)}'+(' • Cancelado' if self.cancel.is_set() else ' • Listo'))
                    if self.index:self.prev.state(['!disabled'])
                    if self.index+PAGE<len(self.items):self.next.state(['!disabled'])
                elif i<len(self.widgets):
                    label=self.widgets[i]
                    if result is None:label.configure(text='No decodificable',image='')
                    else:
                        photo=ImageTk.PhotoImage(result,master=self); label.configure(image=photo,text=''); label.image=photo
        except queue.Empty:pass
        if not self.closed:self.after(100,self.poll)
    def move(self,direction):
        if not self.active and 0<=self.index+direction*PAGE<len(self.items):self.index+=direction*PAGE; self.render()
    def cancel_load(self):self.cancel.set()
    def select(self,key):self.choose(key); self.close()
    def close(self):self.closed=True; self.cancel.set(); self.destroy()
