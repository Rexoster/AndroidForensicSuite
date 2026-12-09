"""Shared desktop theme, standard Tk only."""
import tkinter as tk
from tkinter import ttk
BG='#0b1220'; PANEL='#142033'; ALT='#1b2a40'; TEXT='#e8f0fc'; MUTED='#a8bbd3'; ACCENT='#42d8c4'; BLUE='#2e6ef2'; BORDER='#2a3b53'; WARN='#ffc475'

def apply(root):
    root.configure(background=BG); root.option_add('*TCombobox*Listbox.background',PANEL); root.option_add('*TCombobox*Listbox.foreground',TEXT); root.option_add('*TCombobox*Listbox.selectBackground',BLUE)
    s=ttk.Style(root); s.theme_use('clam')
    s.configure('.',background=BG,foreground=TEXT,font=('Segoe UI',10),bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER,focuscolor=ACCENT)
    s.configure('TFrame',background=BG); s.configure('TNotebook',background=BG,borderwidth=0); s.configure('TNotebook.Tab',background=ALT,foreground=MUTED,padding=(16,9)); s.map('TNotebook.Tab',background=[('selected',PANEL),('active',BORDER)],foreground=[('selected',ACCENT),('active',TEXT)]); s.configure('Panel.TFrame',background=PANEL); s.configure('TLabel',background=BG,foreground=TEXT)
    s.configure('Section.TLabel',background=BG,foreground=TEXT,font=('Segoe UI',17,'bold')); s.configure('Title.TLabel',background=BG,foreground=TEXT,font=('Segoe UI',23,'bold')); s.configure('Sub.TLabel',foreground=MUTED,font=('Segoe UI',10)); s.configure('Kicker.TLabel',foreground=ACCENT,font=('Segoe UI',10,'bold')); s.configure('Panel.TLabel',background=PANEL,foreground=TEXT); s.configure('Metric.TLabel',background=PANEL,foreground=ACCENT,font=('Segoe UI',19,'bold')); s.configure('MutedPanel.TLabel',background=PANEL,foreground=MUTED,font=('Segoe UI',9)); s.configure('TLabelframe',background=BG,bordercolor=BORDER,relief='solid'); s.configure('TLabelframe.Label',background=BG,foreground=ACCENT,font=('Segoe UI',10,'bold'))
    s.configure('TButton',background=ALT,foreground=TEXT,padding=(10,6),borderwidth=1); s.map('TButton',background=[('disabled',PANEL),('active','#2b405e')],foreground=[('disabled','#64748b')]); s.configure('Compact.TButton',padding=(7,2)); s.configure('Accent.TButton',background=ACCENT,foreground='#062923',font=('Segoe UI',10,'bold'),padding=(13,8)); s.map('Accent.TButton',background=[('disabled',ALT),('active','#80f0df')],foreground=[('disabled',MUTED),('active','#062923')]); s.configure('TEntry',fieldbackground=PANEL,foreground=TEXT,insertcolor=TEXT,padding=5); s.configure('TCombobox',fieldbackground=PANEL,foreground=TEXT,arrowcolor=ACCENT,padding=5); s.map('TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',TEXT)]); s.configure('TCheckbutton',background=BG,foreground=TEXT,indicatorbackground=ALT); s.map('TCheckbutton',background=[('active',BG)],indicatorbackground=[('selected',ACCENT)],foreground=[('disabled',MUTED)]); s.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=28,borderwidth=0); s.configure('Treeview.Heading',background=ALT,foreground=MUTED,font=('Segoe UI',10,'bold')); s.map('Treeview',background=[('selected',BLUE)],foreground=[('selected','white')]); s.configure('Horizontal.TProgressbar',background=ACCENT,troughcolor=ALT,bordercolor=ALT); s.configure('Vertical.TScrollbar',background=ALT,troughcolor=BG,arrowcolor=MUTED)
    return s

def metric(parent,label,variable):
    f=ttk.Frame(parent,style='Panel.TFrame',padding=(12,5)); ttk.Label(f,text=label,style='MutedPanel.TLabel').pack(anchor='w'); ttk.Label(f,textvariable=variable,style='Metric.TLabel').pack(anchor='w'); return f

def log_widget(parent,**kw):
    return tk.Text(parent,background=PANEL,foreground=TEXT,insertbackground=TEXT,selectbackground=BLUE,relief='flat',padx=10,pady=10,**kw)
