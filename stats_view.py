import tkinter as tk
from tkinter import ttk, filedialog
import queue, threading
import theme, case_stats

def show(parent,root):
    w=tk.Toplevel(parent); w.title('AFS | Panel de resultados'); w.geometry('740x540'); w.minsize(620,450); w.configure(bg=theme.BG)
    f=ttk.Frame(w,padding=20); f.pack(fill='both',expand=True)
    ttk.Label(f,text='ANÁLISIS  /  RESULTADOS',style='Kicker.TLabel').pack(anchor='w'); ttk.Label(f,text='Distribución de evidencias',style='Title.TLabel').pack(anchor='w')
    ttk.Label(f,text=str(root),style='Sub.TLabel',wraplength=650).pack(anchor='w',pady=5)
    row=ttk.Frame(f); row.pack(fill='x',pady=12); total=tk.StringVar(value='…'); size=tk.StringVar(value='…'); theme.metric(row,'ARCHIVOS EN CARPETA',total).pack(side='left',fill='x',expand=True,padx=(0,8)); theme.metric(row,'TAMAÑO TOTAL',size).pack(side='left',fill='x',expand=True)
    chart=ttk.Frame(f); chart.pack(fill='both',expand=True); status=tk.StringVar(value='Contabilizando…'); ttk.Label(f,textvariable=status,wraplength=650,style='Sub.TLabel').pack(anchor='w')
    q=queue.Queue(); cancel=threading.Event()
    def work():
        try:q.put((True,case_stats.summarize(root,cancel)))
        except Exception as e:q.put((False,str(e)))
    def poll():
        try:ok,data=q.get_nowait()
        except queue.Empty:w.after(100,poll);return
        if not ok:status.set(data);return
        total.set(f"{data['archivos']:,}"); size.set(f"{data['bytes']/1048576:,.2f} MiB"); status.set(data['nota'])
        for kind,count in sorted(data['categorias'].items(),key=lambda x:-x[1]):
            line=ttk.Frame(chart); line.pack(fill='x',pady=5); ttk.Label(line,text=kind.replace('_',' ').title(),width=15).pack(side='left'); ttk.Progressbar(line,maximum=max(1,data['archivos']),value=count).pack(side='left',fill='x',expand=True,padx=10); ttk.Label(line,text=f'{count:,}',width=12).pack(side='right')
    def close():cancel.set();w.destroy()
    w.protocol('WM_DELETE_WINDOW',close); threading.Thread(target=work,daemon=True).start(); w.after(100,poll); return w
