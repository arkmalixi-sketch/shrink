"""Shrink by arky: small local-first desktop interface."""
import os, queue, subprocess, sys, threading, tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from engine import process, probe, plan_media, describe_media, describe_plan, ProcessingError, DEFAULT_MB, Cancelled
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
except ImportError:
    TkinterDnD = None

BG='#111b17'; PANEL='#1d2c25'; TEXT='#f0f5f1'; MUTED='#a8bdb0'; GREEN='#8de0ac'

class App:
    def __init__(self, root):
        self.root=root; root.title('Shrink by arky'); root.geometry('620x760'); root.minsize(560,730); root.configure(bg=BG)
        self.file=None; self.info=None; self.dest=None; self.last=None; self.busy=False; self.events=queue.Queue(); self.cancel=threading.Event(); self.inspection_id=0; self.inspect_cancel=threading.Event()
        self.mode=tk.StringVar(value='Smart'); self.target=tk.StringVar(value=str(DEFAULT_MB)); self.status=tk.StringVar(value='Ready when you are.'); self.filelabel=tk.StringVar(value='Choose an image, audio or video file'); self.folderlabel=tk.StringVar(value='Save beside the original file'); self.results=tk.StringVar(value=''); self.details=tk.StringVar(value=''); self.hint=tk.StringVar(value=''); self.plan_text=tk.StringVar(value='Choose a file to preview the processing plan.')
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
        label('DROP A FILE HERE',size=13,color=GREEN,parent=self.drop).pack(anchor='w'); label(var=self.filelabel,parent=self.drop).pack(anchor='w',pady=(8,2)); label(var=self.details,color=GREEN,parent=self.drop).pack(anchor='w'); label(var=self.hint,color=MUTED,parent=self.drop,size=10).pack(anchor='w',pady=(2,8))
        self.browse=ttk.Button(self.drop,text='Browse file',command=self.pick,style='ShrinkPrimary.TButton'); self.browse.pack(anchor='w')
        if TkinterDnD:
            self.drop.drop_target_register(DND_FILES); self.drop.dnd_bind('<<Drop>>',self.dropped)
        else: label('Drag & drop unavailable in this developer environment; use Browse.',color=MUTED,parent=self.drop).pack(anchor='w')
        label('Maximum output size (MB, decimal)',color=MUTED).pack(anchor='w',pady=(16,4))
        row=tk.Frame(outer,bg=BG); row.pack(fill='x'); self.entry=ttk.Entry(row,textvariable=self.target,width=12); self.entry.pack(side='left'); self.preset=ttk.Button(row,text='Discord Free · 19.5 MB',command=lambda:self.target.set('19.5'),style='Shrink.TButton'); self.preset.pack(side='left',padx=10)
        label('Processing mode',color=MUTED).pack(anchor='w',pady=(16,4)); modes=tk.Frame(outer,bg=BG); modes.pack(fill='x')
        self.mode_buttons=[]
        for m in ('Smart','Compress','Split'):
            radio=ttk.Radiobutton(modes,text=m,variable=self.mode,value=m,style='Shrink.TRadiobutton')
            radio.pack(side='left',padx=(0,18)); self.mode_buttons.append(radio)
            if m=='Split': self.split_button=radio
        label(var=self.plan_text,color=MUTED).pack(anchor='w',pady=(4,0))
        self.folder=ttk.Button(outer,text='Choose output folder',command=self.pick_folder,style='Shrink.TButton'); self.folder.pack(anchor='w',pady=(14,4)); label(var=self.folderlabel,color=MUTED).pack(anchor='w')
        actions=tk.Frame(outer,bg=BG); actions.pack(fill='x',pady=(16,8)); self.start=ttk.Button(actions,text='Start processing',command=self.start_job,style='ShrinkPrimary.TButton',state='disabled'); self.start.pack(side='left',fill='x',expand=True); self.stop=ttk.Button(actions,text='Cancel',command=self.cancel.set,state='disabled',style='Shrink.TButton'); self.stop.pack(side='left',padx=(8,0))
        self.bar=ttk.Progressbar(outer,mode='indeterminate',style='Shrink.Horizontal.TProgressbar'); self.bar.pack(fill='x'); label(var=self.status,color=GREEN).pack(anchor='w',pady=7); label(var=self.results,color=TEXT).pack(anchor='w')
        self.openbtn=ttk.Button(outer,text='Open results folder',command=self.open_result,state='disabled',style='Shrink.TButton'); self.openbtn.pack(anchor='w',pady=6)
        label('Offline processing · Originals untouched · Created by arky',color=MUTED,size=10).pack(side='bottom',anchor='w')
        self.target.trace_add('write',lambda *_:self.refresh_plan()); self.mode.trace_add('write',lambda *_:self.refresh_plan())
        root.protocol('WM_DELETE_WINDOW',self.close); root.after(100,self.poll)
    def refresh_plan(self):
        if self.busy: return
        self.start.configure(state='disabled',text='Start processing')
        if not self.info: return
        try:
            plan=plan_media(self.info,float(self.target.get()),self.mode.get())
        except (ValueError,ProcessingError) as e:
            self.plan_text.set(str(e) if isinstance(e,ProcessingError) else 'Enter a valid size in MB.')
            return
        self.plan_text.set(describe_plan(plan))
        self.start.configure(state='normal',text='Save unchanged copy' if plan.kind=='copy' else 'Start processing')
    def set_file(self,path,source='browse'):
        if self.busy: return
        self.inspect_cancel.set(); self.inspect_cancel=threading.Event()
        cancel=self.inspect_cancel; self.inspection_id+=1; request=self.inspection_id
        self.file=None; self.info=None; self.last=None
        self.start.configure(state='disabled',text='Start processing'); self.openbtn.configure(state='disabled')
        self.details.set(''); self.hint.set(''); self.results.set('')
        self.plan_text.set('Checking the selected file…')
        self.filelabel.set(path.name)
        self.status.set('Inspecting file…')
        def inspect():
            try:
                actual=path.resolve(strict=True)
                if not actual.is_file(): raise ProcessingError('Choose a single media file, not a folder.')
                info=probe(actual,cancel)
                self.events.put(('inspection',(request,actual,info,source)))
            except Cancelled: pass
            except Exception as e:
                self.events.put(('inspection_error',(request,str(e))))
        threading.Thread(target=inspect,daemon=True).start()
    def dropped(self,event):
        if self.busy: return
        try: paths=self.root.tk.splitlist(event.data)
        except tk.TclError:
            messagebox.showinfo('Shrink','Could not read the drop. Export the file to Finder or File Explorer and try again.')
            return
        if len(paths)>1:
            messagebox.showinfo('Shrink','Choose one file at a time. If this came from Photos, export the intended video to Finder first.')
            return
        if paths: self.set_file(Path(paths[0]),source='drop')
    def pick(self):
        if self.busy: return
        p=filedialog.askopenfilename(filetypes=[('Supported media','*.jpg *.jpeg *.png *.mp4 *.mov *.mkv *.avi *.webm *.m4v *.wmv *.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.aiff *.aif'),('Images','*.jpg *.jpeg *.png'),('Video','*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.wmv'),('Audio','*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.aiff *.aif'),('All files','*')]);
        if p: self.set_file(Path(p))
    def pick_folder(self):
        if self.busy: return
        p=filedialog.askdirectory();
        if p: self.dest=Path(p); self.folderlabel.set(str(self.dest))
    def set_settings_locked(self, locked):
        # Do not let the displayed settings diverge from the active job.
        state='disabled' if locked else 'normal'
        for widget in (self.browse,self.entry,self.preset,self.folder,*self.mode_buttons):
            widget.configure(state=state)
        if not locked and self.info and self.info.image:
            self.split_button.configure(state='disabled')
        self.stop.configure(state='normal' if locked else 'disabled')
    def start_job(self):
        if self.busy: return
        if not self.file or not self.info: return
        try:
            target=float(self.target.get()); plan_media(self.info,target,self.mode.get())
        except (ValueError,ProcessingError): self.refresh_plan(); return
        self.busy=True; self.cancel.clear(); self.results.set(''); self.openbtn.config(state='disabled'); self.start.config(state='disabled'); self.set_settings_locked(True); self.status.set('Starting processing…'); self.bar.start(12)
        source=self.file; dest=self.dest or source.parent; mode=self.mode.get()
        def work():
            try:
                before=source.stat().st_size
                outputs=process(source,dest,target,mode,self.cancel,lambda s:self.events.put(('status',s)))
                self.events.put(('done',(outputs,before)))
            except Cancelled: self.events.put(('error','Cancelled. No incomplete files kept.'))
            except Exception as e: self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=='inspection':
                    request,path,info,source=value
                    if request!=self.inspection_id: continue
                    self.file=path; self.info=info; self.details.set(describe_media(info))
                    self.split_button.configure(state='disabled' if info.image else 'normal')
                    if info.image and self.mode.get()=='Split': self.mode.set('Smart')
                    if info.image and source=='drop' and sys.platform=='darwin':
                        self.hint.set('Image received. If you meant a Photos video, export it to Finder first.')
                    self.status.set('File checked · Ready to process'); self.refresh_plan(); continue
                if kind=='inspection_error':
                    request,message=value
                    if request!=self.inspection_id: continue
                    self.details.set('File not supported'); self.plan_text.set('Choose another file.')
                    self.status.set('Could not open this file'); self.results.set(message[:500]); continue
                if kind=='status': self.status.set(value); continue
                self.busy=False; self.bar.stop(); self.set_settings_locked(False); self.refresh_plan()
                if kind=='done':
                    outputs,before=value
                    self.last=outputs[0].parent
                    self.status.set('Already fits · Unchanged copy ready' if len(outputs)==1 and outputs[0].stem.endswith('_ready') else 'Verified · Ready to share')
                    sizes=[p.stat().st_size for p in outputs]
                    if len(sizes)==1:
                        self.results.set(f'{before/1e6:.2f} MB original → {sizes[0]/1e6:.2f} MB output')
                    else:
                        self.results.set(f'{len(sizes)} clips · Largest: {max(sizes)/1e6:.2f} MB · Total: {sum(sizes)/1e6:.2f} MB')
                    self.openbtn.config(state='normal')
                else: self.status.set('Processing stopped'); self.results.set(value[:500])
        except queue.Empty: pass
        self.root.after(100,self.poll)
    def open_result(self):
        if not self.last:return
        if os.name=='nt': os.startfile(self.last)
        elif sys.platform=='darwin': subprocess.Popen(['open',str(self.last)])
        else: subprocess.Popen(['xdg-open',str(self.last)])
    def close(self):
        self.inspect_cancel.set()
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
