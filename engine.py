"""Offline media compression; only verified MP4 and M4A outputs are published."""
from __future__ import annotations
import json, math, os, shutil, subprocess, sys, tempfile, threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

DEFAULT_MB = 19.5

class ProcessingError(RuntimeError): pass
class Cancelled(ProcessingError): pass

@dataclass(frozen=True)
class Media:
    duration: float
    size: int
    bitrate: int
    audio: bool
    video: bool = True
    channels: int = 0


def tool(name: str) -> str:
    suffix = '.exe' if os.name == 'nt' else ''
    roots = [Path(sys.executable).parent, Path(__file__).resolve().parent]
    if getattr(sys, '_MEIPASS', None): roots.insert(0, Path(sys._MEIPASS))
    for root in roots:
        for candidate in (root / 'bin' / (name + suffix), root / (name + suffix)):
            if candidate.is_file(): return str(candidate)
    if getattr(sys, 'frozen', False): raise ProcessingError(f'Bundled {name} is missing. Re-extract the complete package.')
    found = shutil.which(name)
    if not found: raise ProcessingError(f'{name} not found. Use a complete portable package or put {name}{suffix} in the bin folder.')
    return found


def run(args: list[str], cancel: threading.Event) -> str:
    if cancel.is_set(): raise Cancelled('Cancelled.')
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, creationflags=flags)
    except OSError as e: raise ProcessingError(str(e)) from e
    while True:
        if cancel.is_set():
            p.terminate()
            try: p.communicate(timeout=3)
            except subprocess.TimeoutExpired: p.kill(); p.communicate()
            raise Cancelled('Cancelled.')
        try: out, err = p.communicate(timeout=.2); break
        except subprocess.TimeoutExpired: continue
    if p.returncode: raise ProcessingError(err.decode('utf-8', 'replace')[-1800:] or 'Media processing failed.')
    return out.decode('utf-8', 'replace')


def probe(path: Path, cancel: threading.Event) -> Media:
    raw = run([tool('ffprobe'), '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)], cancel)
    try:
        data = json.loads(raw); fmt = data['format']; streams = data['streams']
        duration = float(fmt['duration']); size = path.stat().st_size
        video = any(s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic', 0) for s in streams)
        audio = next((s for s in streams if s['codec_type'] == 'audio'), None)
        if not math.isfinite(duration) or duration <= 0 or not (video or audio):
            raise ValueError('No playable media stream')
        return Media(duration, size, int(size * 8 / duration), audio is not None,
                     video, int(audio.get('channels', 0)) if audio else 0)
    except (KeyError, ValueError, TypeError) as e: raise ProcessingError('Could not determine audio or video duration or streams.') from e


def video_budget(limit: int, duration: float, audio: bool, factor: float=.92) -> tuple[int,int]:
    total = int(limit * 8 * factor / duration)
    audio_rate = min(128_000, max(32_000, total // 5)) if audio else 0
    return total - audio_rate, audio_rate


def encode(source: Path, target: Path, start: float, duration: float, limit: int,
           info: Media, scratch: Path, cancel: threading.Event,
           report: Callable[[str],None]) -> None:
    bitrate, audio_rate = video_budget(limit, duration, info.audio)
    bitrate = min(bitrate, max(150_000, info.bitrate))
    if bitrate < 35_000: raise ProcessingError('Too little bitrate for a single clip. Try Smart or Split mode.')
    ff = tool('ffmpeg')
    for attempt in range(5):
        if bitrate < 20_000: break
        height = 1080 if bitrate >= 3_000_000 else 720 if bitrate >= 900_000 else 480 if bitrate >= 350_000 else 360 if bitrate >= 120_000 else 240
        width = round(height*16/9)
        vf = f"scale=w='min({width},iw)':h='min({height},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"
        common = [ff, '-hide_banner', '-loglevel','error','-nostdin','-y','-ss',f'{start:.6f}', '-i',str(source), '-t',f'{duration:.6f}', '-map','0:V:0','-map_metadata','-1','-map_chapters','-1','-sn','-dn','-vf',vf,'-c:v','libx264','-pix_fmt','yuv420p','-preset','fast','-b:v',str(bitrate),'-passlogfile',str(scratch/'pass')]
        report(f'Encoding pass 1/2 (attempt {attempt+1})')
        run(common+['-pass','1','-an','-f','null',os.devnull],cancel)
        audio = ['-map','0:a:0?','-c:a','aac','-b:a',str(audio_rate),'-ac','2'] if info.audio else ['-an']
        report('Encoding pass 2/2')
        run(common+['-pass','2']+audio+['-movflags','+faststart',str(target)],cancel)
        actual = target.stat().st_size
        if 0 < actual <= limit:
            if not probe(target,cancel).video:
                raise ProcessingError('Encoded file is missing its video stream.')
            return
        target.unlink(missing_ok=True)
        bitrate = int(bitrate * min(.85, limit / max(actual,1) * .90))
        audio_rate = int(audio_rate*.85) if audio_rate else 0
    raise ProcessingError('Could not fit this clip under the target. Choose Split or a larger limit.')



def audio_max_rate(info: Media) -> int:
    return 128_000 if info.channels == 1 else 192_000


def encode_audio(source: Path, target: Path, start: float, duration: float,
                 limit: int, info: Media, cancel: threading.Event,
                 report: Callable[[str], None]) -> None:
    # AAC-LC is part of the bundled FFmpeg build and needs no extra codec.
    # The output is a lossy listening copy, never a replacement for a WAV master.
    rate = min(audio_max_rate(info), int(limit * 8 * .88 / duration))
    channels = max(1, min(2, info.channels or 2))
    for attempt in range(5):
        if rate < 16_000:
            break
        report(f'Encoding audio (attempt {attempt + 1})')
        run([tool('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
             '-ss', f'{start:.6f}', '-i', str(source), '-t', f'{duration:.6f}',
             '-map', '0:a:0', '-map_metadata', '-1', '-map_chapters', '-1',
             '-vn', '-sn', '-dn', '-c:a', 'aac', '-profile:a', 'aac_low',
             '-ac', str(channels), '-ar', '48000', '-b:a', str(rate),
             '-movflags', '+faststart', str(target)], cancel)
        actual = target.stat().st_size
        if 0 < actual <= limit:
            result = probe(target, cancel)
            if not result.audio or result.video:
                raise ProcessingError('Encoded file is missing its audio-only stream.')
            return
        target.unlink(missing_ok=True)
        rate = int(rate * min(.85, limit / max(actual, 1) * .9))
    raise ProcessingError('Could not fit this audio under the target. Choose Split or a larger limit.')


def process(source: Path, output: Path, target_mb: float=DEFAULT_MB, mode: str='Smart',
            cancel: threading.Event | None=None, report: Callable[[str],None]=lambda _:None) -> list[Path]:
    cancel = cancel or threading.Event()
    source = source.resolve(); output = output.resolve()
    if not source.is_file(): raise ProcessingError('Choose an audio or video file.')
    if not math.isfinite(target_mb) or not .1 <= target_mb <= 1000: raise ProcessingError('Enter a target between 0.1 and 1000 MB.')
    if mode not in ('Smart','Compress','Split'): raise ProcessingError('Unknown mode.')
    limit = int(target_mb*1_000_000)
    report('Analyzing media…'); info = probe(source,cancel)
    output.mkdir(parents=True,exist_ok=True)
    # Each job gets its own unique directory; no original or prior output is overwritten.
    folder = Path(tempfile.mkdtemp(prefix='Shrink-',dir=output))
    results=[]
    try:
        if info.video:
            single_rate, _ = video_budget(limit, info.duration, info.audio)
            minimum = 550_000
            desired = max(minimum, min(info.bitrate, 3_000_000))
        else:
            single_rate = int(limit * 8 * .88 / info.duration)
            minimum = 64_000
            desired = audio_max_rate(info)
        split = mode == 'Split' or (mode == 'Smart' and info.size > limit and single_rate < minimum)
        # Re-encode at exact boundaries instead of creating broken binary chunks.
        extension = '.mp4' if info.video else '.m4a'
        parts = max(1, math.ceil(info.duration * desired / (limit*8*.85))) if split else 1
        if parts > 500: raise ProcessingError('More than 500 clips would be needed; increase the target size.')
        with tempfile.TemporaryDirectory(prefix='shrink-work-') as temp:
            scratch=Path(temp)
            for i in range(parts):
                if cancel.is_set(): raise Cancelled('Cancelled.')
                start=info.duration*i/parts; end=info.duration*(i+1)/parts
                name=f'{source.stem}_part_{i+1:03}{extension}' if parts>1 else f'{source.stem}_shrink{extension}'
                report(f'Clip {i+1} of {parts}')
                dest=folder/name
                progress = lambda msg: report(f'Clip {i+1}/{parts} · {msg}')
                if info.video:
                    encode(source,dest,start,end-start,limit,info,scratch,cancel,progress)
                else:
                    encode_audio(source,dest,start,end-start,limit,info,cancel,progress)
                results.append(dest)
        if not all(0 < p.stat().st_size <= limit for p in results): raise ProcessingError('Output size verification failed.')
        return results
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True)
        raise
