"""Shrink by arky: small local-first desktop interface."""
import os, queue, subprocess, sys, threading, tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from engine import process, DEFAULT_MB, Cancelled
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
except ImportError:
    TkinterDnD = None

BG='#111b17'; PANEL='#1d2c25'; TEXT='#f0f5f1'; MUTED='#a8bdb0'; GREEN='#8de0ac'

class App:
    def __init__(self, root):
        self.root=root; root.title('Shrink by arky'); root.geometry('620x700'); root.minsize(560,680); root.configure(bg=BG)
        self.file=None; self.dest=None; self.last=None; self.busy=False; self.events=queue.Queue(); self.cancel=threading.Event()
        self.mode=tk.StringVar(value='Smart'); self.target=tk.StringVar(value=str(DEFAULT_MB)); self.status=tk.StringVar(value='Ready when you are.'); self.filelabel=tk.StringVar(value='Choose an image, audio or video file'); self.folderlabel=tk.StringVar(value='Save beside the original file'); self.results=tk.StringVar(value='')
        style=ttk.Style(root); style.theme_use('clam'); style.configure('Shrink.Horizontal.TProgressbar', background=GREEN, troughcolor=PANEL)
        # Native macOS tk.Button ignores custom backgrounds but honors text colors.
        # Use theme-managed controls with explicit contrast in all states.
        style.configure('Shrink.TButton',background=PANEL,foreground=TEXT,padding=(12,7),borderwidth=1)
        style.map('Shrink.TButton',background=[('disabled','#28352e'),('active','#365444')],foreground=[('disabled','#8a9c90'),('!disabled',TEXT)])
        style.configure('ShrinkPrimary.TButton',background=GREEN,foreground=BG,padding=(14,10),borderwidth=1)
        style.map('ShrinkPrimary.TButton',background=[('disabled','#28352e'),('active','#b1edc5')],foreground=[('disabled','#8a9c90'),('!disabled',BG)])
        style.configure('Shrink.TRadiobutton',background=BG,foreground=TEXT,padding=(0,2))
        style.map('Shrink.TRadiobutton',background=[('active',BG)],foreground=[('active',GREEN)])
        outer=tk.Frame(root,bg=BG,padx=26,pady=22); outer.pack(fill='both',expand=True)
        def label(text=None,var=None,size=11,color=TEXT,parent=outer):
            return tk.Label(parent,text=text,textvariable=var,font=('TkDefaultFont',size),bg=parent['bg'],fg=color,anchor='w',justify='left',wraplength=520)
        label('shrink.',size=30,color=GREEN).pack(anchor='w'); label('Small files. Big moments.',color=MUTED).pack(anchor='w',pady=(0,18))
        self.drop=tk.Frame(outer,bg=PANEL,padx=20,pady=16); self.drop.pack(fill='x')
        label('DROP A FILE HERE',size=13,color=GREEN,parent=self.drop).pack(anchor='w'); label(var=self.filelabel,parent=self.drop).pack(anchor='w',pady=8)
        self.browse=ttk.Button(self.drop,text='Browse file',command=self.pick,style='ShrinkPrimary.TButton'); self.browse.pack(anchor='w')
        if TkinterDnD:
            self.drop.drop_target_register(DND_FILES); self.drop.dnd_bind('<<Drop>>',self.dropped)
        else: label('Drag & drop unavailable in this developer environment; use Browse.',color=MUTED,parent=self.drop).pack(anchor='w')
        label('Maximum output size (MB, decimal)',color=MUTED).pack(anchor='w',pady=(16,4))
        row=tk.Frame(outer,bg=BG); row.pack(fill='x'); self.entry=ttk.Entry(row,textvariable=self.target,width=12); self.entry.pack(side='left'); ttk.Button(row,text='Discord Free · 19.5 MB',command=lambda:self.target.set('19.5'),style='Shrink.TButton').pack(side='left',padx=10)
        label('Processing mode',color=MUTED).pack(anchor='w',pady=(16,4)); modes=tk.Frame(outer,bg=BG); modes.pack(fill='x')
        for m in ('Smart','Compress','Split'):
            ttk.Radiobutton(modes,text=m,variable=self.mode,value=m,style='Shrink.TRadiobutton').pack(side='left',padx=(0,18))
        label('Smart keeps compatible files that fit, or splits long audio/video.',color=MUTED).pack(anchor='w')
        self.folder=ttk.Button(outer,text='Choose output folder',command=self.pick_folder,style='Shrink.TButton'); self.folder.pack(anchor='w',pady=(14,4)); label(var=self.folderlabel,color=MUTED).pack(anchor='w')
        actions=tk.Frame(outer,bg=BG); actions.pack(fill='x',pady=(16,8)); self.start=ttk.Button(actions,text='Start processing',command=self.start_job,style='ShrinkPrimary.TButton'); self.start.pack(side='left',fill='x',expand=True); self.stop=ttk.Button(actions,text='Cancel',command=self.cancel.set,state='disabled',style='Shrink.TButton'); self.stop.pack(side='left',padx=(8,0))
        self.bar=ttk.Progressbar(outer,mode='indeterminate',style='Shrink.Horizontal.TProgressbar'); self.bar.pack(fill='x'); label(var=self.status,color=GREEN).pack(anchor='w',pady=7); label(var=self.results,color=TEXT).pack(anchor='w')
        self.openbtn=ttk.Button(outer,text='Open results folder',command=self.open_result,state='disabled',style='Shrink.TButton'); self.openbtn.pack(anchor='w',pady=6)
        label('Offline processing · Originals untouched · Created by arky',color=MUTED,size=10).pack(side='bottom',anchor='w')
        root.protocol('WM_DELETE_WINDOW',self.close); root.after(100,self.poll)
    def set_file(self,path):
        if not self.busy and path.is_file():
            self.file=path.resolve(); self.filelabel.set(f'{path.name}  ·  {path.stat().st_size/1e6:.2f} MB')
    def dropped(self,event):
        paths=self.root.tk.splitlist(event.data)
        if paths: self.set_file(Path(paths[0]))
    def pick(self):
        if self.busy: return
        p=filedialog.askopenfilename(filetypes=[('Supported media','*.jpg *.jpeg *.png *.mp4 *.mov *.mkv *.avi *.webm *.m4v *.wmv *.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.aiff *.aif'),('Images','*.jpg *.jpeg *.png'),('Video','*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.wmv'),('Audio','*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.aiff *.aif'),('All files','*')]);
        if p: self.set_file(Path(p))
    def pick_folder(self):
        if self.busy: return
        p=filedialog.askdirectory();
        if p: self.dest=Path(p); self.folderlabel.set(str(self.dest))
    def start_job(self):
        if self.busy: return
        if not self.file: messagebox.showinfo('Shrink','Choose an image, audio or video file first.'); return
        try: target=float(self.target.get())
        except ValueError: messagebox.showerror('Shrink','Enter a number in MB.'); return
        self.busy=True; self.cancel.clear(); self.results.set(''); self.openbtn.config(state='disabled'); self.start.config(state='disabled'); self.stop.config(state='normal'); self.bar.start(12)
        source=self.file; dest=self.dest or source.parent; mode=self.mode.get()
        def work():
            try: self.events.put(('done',process(source,dest,target,mode,self.cancel,lambda s:self.events.put(('status',s)))))
            except Cancelled: self.events.put(('error','Cancelled. No incomplete files kept.'))
            except Exception as e: self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=='status': self.status.set(value); continue
                self.busy=False; self.bar.stop(); self.start.config(state='normal'); self.stop.config(state='disabled')
                if kind=='done':
                    self.last=value[0].parent; self.status.set('Already fits · Unchanged copy ready' if len(value)==1 and value[0].stem.endswith('_ready') else 'Verified · Ready to share'); self.results.set(f'{len(value)} file(s) · Largest: {max(p.stat().st_size for p in value)/1e6:.2f} MB'); self.openbtn.config(state='normal')
                else: self.status.set('Processing stopped'); self.results.set(value[:500])
        except queue.Empty: pass
        self.root.after(100,self.poll)
    def open_result(self):
        if not self.last:return
        if os.name=='nt': os.startfile(self.last)
        elif sys.platform=='darwin': subprocess.Popen(['open',str(self.last)])
        else: subprocess.Popen(['xdg-open',str(self.last)])
    def close(self):
        if self.busy:
            if messagebox.askyesno('Shrink','Cancel processing and close?'):
                self.cancel.set(); self.root.after(200,self.wait_close)
        else: self.root.destroy()
    def wait_close(self):
        if self.busy:self.root.after(200,self.wait_close)
        else:self.root.destroy()

def launch():
    if len(sys.argv)==3 and sys.argv[1]=='--self-test':
        from portable_self_test import self_test
        return self_test(Path(sys.argv[2]))
    root=TkinterDnD.Tk() if TkinterDnD else tk.Tk()
    App(root); root.mainloop()
    return 0

if __name__=='__main__':
    sys.exit(launch())
