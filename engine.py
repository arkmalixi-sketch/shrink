"""Offline media compression; only verified, size-limited media outputs are published."""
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
    image: str = ""
    width: int = 0
    height: int = 0
    compatible_copy: bool = False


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
    try:
        raw = run([tool('ffprobe'), '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)], cancel)
    except Cancelled:
        raise
    except ProcessingError as e:
        raise ProcessingError('Could not read this file. Choose a valid JPEG, PNG, audio or video file.') from e
    try:
        data = json.loads(raw); fmt = data['format']; streams = data['streams']
        size = path.stat().st_size
        formats = set(fmt.get('format_name', '').split(','))
        video = next((v for v in streams if v['codec_type'] == 'video'
                      and not v.get('disposition', {}).get('attached_pic', 0)), None)
        audio = next((a for a in streams if a['codec_type'] == 'audio'), None)
        codec = video.get('codec_name', '') if video else ''
        suffix = path.suffix.lower()
        # Static images must never fall into the two-pass video encoder.
        image_formats = {'image2', 'image2pipe', 'jpeg_pipe', 'png_pipe'}
        if video and not audio and formats & image_formats and codec in {'mjpeg', 'png'}:
            width, height = int(video['width']), int(video['height'])
            if min(width, height) < 1:
                raise ValueError('Invalid image dimensions')
            image = 'jpeg' if codec == 'mjpeg' else 'png'
            # Only matching extensions can be copied unchanged; otherwise re-encode with a correct extension.
            copy = suffix in (('.jpg', '.jpeg') if image == 'jpeg' else ('.png',))
            return Media(0, size, 0, False, False, 0, image, width, height, copy)
        if formats & {'gif', 'apng', 'webp_pipe', 'image2', 'image2pipe'} or any(f.endswith('_pipe') for f in formats):
            raise ProcessingError('Unsupported image format. Use a static JPEG or PNG; animated images are not supported.')
        duration = float(fmt['duration'])
        if not math.isfinite(duration) or duration <= 0 or not (video or audio):
            raise ValueError('No playable media stream')
        mp4 = 'mp4' in formats
        all_aac = all(x.get('codec_name') == 'aac' for x in streams if x['codec_type'] == 'audio')
        copy = (bool(video) and suffix == '.mp4' and mp4 and codec == 'h264' and video.get('pix_fmt') == 'yuv420p' and all_aac
                or not video and bool(audio) and suffix == '.m4a' and mp4 and all_aac
                or not video and bool(audio) and suffix == '.mp3' and 'mp3' in formats)
        return Media(duration, size, int(size * 8 / duration), audio is not None,
                     bool(video), int(audio.get('channels', 0)) if audio else 0,
                     width=int(video.get('width', 0)) if video else 0,
                     height=int(video.get('height', 0)) if video else 0,
                     compatible_copy=bool(copy))
    except (KeyError, ValueError, TypeError) as e:
        raise ProcessingError('Could not recognize a supported audio, video, JPEG or PNG file.') from e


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


def validate_image(path: Path, cancel: threading.Event) -> None:
    run([tool('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-xerror',
         '-nostdin', '-i', str(path), '-map', '0:v:0', '-frames:v', '1',
         '-f', 'null', os.devnull], cancel)


def copy_ready(source: Path, target: Path, limit: int, cancel: threading.Event) -> None:
    # Chunked copying allows cancellation and retains exact source bytes.
    with source.open('rb') as inp, target.open('xb') as out:
        while True:
            if cancel.is_set():
                raise Cancelled('Cancelled.')
            block = inp.read(1024 * 1024)
            if not block:
                break
            out.write(block)
            if out.tell() > limit:
                raise ProcessingError('Source changed or exceeded the target while copying.')
    if not 0 < target.stat().st_size <= limit:
        raise ProcessingError('Output size verification failed.')
    if cancel.is_set():
        raise Cancelled('Cancelled.')


def encode_image(source: Path, target: Path, limit: int, info: Media,
                 cancel: threading.Event, report: Callable[[str], None]) -> None:
    validate_image(source, cancel)
    ff = tool('ffmpeg')
    long_edge = max(info.width, info.height)
    for attempt in range(12):
        if cancel.is_set():
            raise Cancelled('Cancelled.')
        report(f'Optimizing image (attempt {attempt + 1})')
        # Preserve aspect ratio. For JPEG try reduced quality before reducing dimensions.
        step = attempt // 4 if info.image == 'jpeg' else attempt
        edge = max(1, int(long_edge * (.70 ** step)))
        vf = f"scale=w='min({edge},iw)':h='min({edge},ih)':force_original_aspect_ratio=decrease"
        settings = (['-c:v', 'mjpeg', '-q:v', str((3, 7, 12, 20)[attempt % 4])]
                    if info.image == 'jpeg' else ['-c:v', 'png', '-compression_level', '9', '-pred', 'mixed'])
        run([ff, '-hide_banner', '-loglevel', 'error', '-xerror', '-nostdin', '-y',
             '-i', str(source), '-map', '0:v:0', '-frames:v', '1', '-map_metadata', '-1',
             '-an', '-sn', '-dn', '-vf', vf, *settings, '-update', '1', str(target)], cancel)
        if 0 < target.stat().st_size <= limit:
            result = probe(target, cancel)
            if result.image != info.image:
                raise ProcessingError('Image output format verification failed.')
            validate_image(target, cancel)
            return
        target.unlink(missing_ok=True)
    raise ProcessingError('Could not fit this image under the target. Choose a larger size.')



@dataclass(frozen=True)
class JobPlan:
    kind: str
    parts: int
    extension: str = ''


def target_limit(target_mb: float) -> int:
    if not math.isfinite(target_mb) or not .1 <= target_mb <= 1000:
        raise ProcessingError('Enter a target between 0.1 and 1000 MB.')
    return int(target_mb * 1_000_000)


def plan_media(info: Media, target_mb: float, mode: str) -> JobPlan:
    limit = target_limit(target_mb)
    if mode not in ('Smart', 'Compress', 'Split'):
        raise ProcessingError('Unknown mode.')
    if info.image and mode == 'Split':
        raise ProcessingError('Images cannot be split. Choose Smart or Compress.')
    if info.compatible_copy and info.size <= limit and (mode == 'Smart' or info.image):
        return JobPlan('copy', 1)
    if info.image:
        return JobPlan('image', 1, '.jpg' if info.image == 'jpeg' else '.png')
    if info.video:
        single_rate, _ = video_budget(limit, info.duration, info.audio)
        minimum = 550_000
        desired = max(minimum, min(info.bitrate, 3_000_000))
    else:
        single_rate = int(limit * 8 * .88 / info.duration)
        minimum = 64_000
        desired = audio_max_rate(info)
    split = mode == 'Split' or (mode == 'Smart' and info.size > limit and single_rate < minimum)
    parts = max(1, math.ceil(info.duration * desired / (limit * 8 * .85))) if split else 1
    if parts > 500:
        raise ProcessingError('More than 500 clips would be needed; increase the target size.')
    return JobPlan('video' if info.video else 'audio', parts, '.mp4' if info.video else '.m4a')


def describe_media(info: Media) -> str:
    kind = f'{info.image.upper()} image' if info.image else ('Video' if info.video else 'Audio')
    fields = [kind, f'{info.size / 1e6:.2f} MB']
    if info.width and info.height:
        fields.append(f'{info.width} × {info.height}')
    if not info.image:
        seconds = round(info.duration)
        fields.append(f'{seconds // 60}:{seconds % 60:02d}')
    return '  ·  '.join(fields)


def describe_plan(plan: JobPlan) -> str:
    if plan.kind == 'copy':
        return 'Already under limit — save an unchanged copy.'
    if plan.kind == 'image':
        return f'Optimize {plan.extension[1:].upper()} image. Dimensions may decrease.'
    format_name = plan.extension[1:].upper()
    if plan.parts > 1:
        return f'Plan: {plan.parts} sequential {format_name} clips, each within the target if successful.'
    return f'Plan: one {format_name} file, verified against your target.'

def process(source: Path, output: Path, target_mb: float=DEFAULT_MB, mode: str='Smart',
            cancel: threading.Event | None=None, report: Callable[[str],None]=lambda _:None) -> list[Path]:
    cancel = cancel or threading.Event()
    source = source.resolve(); output = output.resolve()
    if not source.is_file(): raise ProcessingError('Choose an audio, video, JPEG or PNG file.')
    limit = target_limit(target_mb)
    report('Analyzing media…'); info = probe(source,cancel)
    plan = plan_media(info, target_mb, mode)
    output.mkdir(parents=True,exist_ok=True)
    # Each job gets its own unique directory; no original or prior output is overwritten.
    folder = Path(tempfile.mkdtemp(prefix='Shrink-',dir=output))
    results=[]
    try:
        if plan.kind == 'copy':
            if info.image:
                validate_image(source, cancel)
            report('Already within limit · Copying unchanged')
            dest = folder / f'{source.stem}_ready{source.suffix.lower()}'
            copy_ready(source, dest, limit, cancel)
            return [dest]
        if plan.kind == 'image':
            dest = folder / f'{source.stem}_shrink{plan.extension}'
            encode_image(source, dest, limit, info, cancel, report)
            return [dest]
        parts, extension = plan.parts, plan.extension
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
