"""Build a portable package using locally supplied, redistributable FFmpeg binaries."""
import argparse, os, platform, shutil, subprocess, sys, tempfile
from pathlib import Path
from runtime_inventory import write_inventory
ROOT=Path(__file__).resolve().parent

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ffmpeg-dir',type=Path,required=True,help='Folder with standalone ffmpeg and ffprobe binaries for this OS/architecture')
    ap.add_argument('--notices-dir',type=Path,required=True,help='Folder with exact FFmpeg build license, notices and corresponding-source distribution instructions')
    args=ap.parse_args(); suffix='.exe' if os.name=='nt' else ''
    tools=[args.ffmpeg_dir.resolve()/(n+suffix) for n in ('ffmpeg','ffprobe')]
    if not all(p.is_file() for p in tools): ap.error('Both FFmpeg and FFprobe executables are required.')
    notices=args.notices_dir.resolve()
    if not notices.is_dir() or not any(notices.iterdir()): ap.error('Third-party license/notice materials are required.')
    for p in tools: subprocess.run([str(p),'-version'],check=True,stdout=subprocess.DEVNULL)
    enc=subprocess.check_output([str(tools[0]),'-hide_banner','-encoders'],text=True)
    if 'libx264' not in enc or ' aac ' not in enc: ap.error('FFmpeg build must include libx264 and AAC encoding.')
    with tempfile.TemporaryDirectory(prefix='shrink-build-') as d:
        temp=Path(d); dist=temp/'dist'
        cmd=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed','--name','Shrink','--collect-all','tkinterdnd2','--distpath',str(dist),'--workpath',str(temp/'work'),'--specpath',str(temp)]
        for p in tools: cmd+=['--add-binary',str(p)+os.pathsep+'bin']
        cmd += [str(ROOT/'app.py')]
        subprocess.run(cmd,check=True,cwd=ROOT)
        bundle=dist/('Shrink.app' if sys.platform=='darwin' else 'Shrink')
        stage=temp/'package'; stage.mkdir(); shutil.copytree(bundle,stage/bundle.name,symlinks=True)
        shutil.copytree(notices,stage/'Third-party-notices'); shutil.copy2(ROOT/'LICENSE',stage/'LICENSE.txt'); shutil.copy2(ROOT/'PORTABLE-README.txt',stage/'README.txt')
        write_inventory(stage, stage/bundle.name)
        out=ROOT/'release'; out.mkdir(exist_ok=True); name=f'Shrink-{platform.system()}-{platform.machine()}'
        if sys.platform=='darwin':
            # ditto preserves macOS app-bundle symlinks and executable permissions.
            dest=out/(name+'.zip'); dest.unlink(missing_ok=True)
            subprocess.run(['ditto','-c','-k','--sequesterRsrc',str(stage),str(dest)],check=True)
        else: dest=Path(shutil.make_archive(str(out/name),'zip',stage))
        print('Created',dest)
if __name__=='__main__': main()
