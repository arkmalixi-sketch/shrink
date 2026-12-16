"""Exercise the actual packaged GUI and bundled media tools; no user data."""
import json, tempfile, threading, traceback, time
from pathlib import Path
from engine import tool, run, process, probe
def self_test(report: Path):
    result={'passed':False}
    try:
        from app import App, TkinterDnD
        if not TkinterDnD: raise RuntimeError('Drag-and-drop dependency missing')
        cancel=threading.Event()
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); src=base/'input video.mp4'
            run([tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=640x360:rate=24','-f','lavfi','-i','sine=frequency=440','-t','6','-c:v','libx264','-preset','ultrafast','-crf','15','-c:a','aac',str(src)],cancel)
            before=src.read_bytes()
            one=process(src,base/'out',.35,'Compress',cancel)
            many=process(src,base/'out',.2,'Split',cancel)
            assert len(one)==1 and len(many)>1
            assert all(0<p.stat().st_size<=350000 for p in one)
            assert all(0<p.stat().st_size<=200000 for p in many)
            assert abs(sum(probe(p,cancel).duration for p in many)-6)<.5
            assert before==src.read_bytes()
            wav=base/'audio input.wav'
            run([tool('ffmpeg'),'-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','12','-c:a','pcm_s16le',str(wav)],cancel)
            before_audio=wav.read_bytes()
            audio_one=process(wav,base/'out',.2,'Compress',cancel)
            audio_many=process(wav,base/'out',.1,'Smart',cancel)
            assert len(audio_one)==1 and len(audio_many)>1
            assert all(p.suffix=='.m4a' and 0<p.stat().st_size<=200000 for p in audio_one)
            assert all(p.suffix=='.m4a' and 0<p.stat().st_size<=100000 for p in audio_many)
            assert all(probe(p,cancel).audio and not probe(p,cancel).video for p in audio_one+audio_many)
            assert abs(sum(probe(p,cancel).duration for p in audio_many)-12)<.4
            assert before_audio==wav.read_bytes()
            jpeg=base/'still image.jpeg'
            run([tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=640x480','-frames:v','1','-q:v','2','-update','1',str(jpeg)],cancel)
            # Verify the extracted app identifies a dropped still image rather than
            # presenting it as a video; the GUI uses the same plan as processing.
            root=TkinterDnD.Tk()
            ui=None
            try:
                ui=App(root)
                ui.mode.set('Split')
                ui.set_file(jpeg,source='drop')
                deadline=time.monotonic()+15
                while ui.info is None and time.monotonic()<deadline:
                    root.update()
                    time.sleep(.05)
                assert ui.info is not None, ui.status.get()
                assert 'JPEG image' in ui.details.get()
                assert ui.mode.get()=='Smart'
                assert ui.split_button.instate(['disabled'])
                assert ui.start.cget('text')=='Save unchanged copy'
                ui.set_file(src)
                deadline=time.monotonic()+15
                while ui.info is None and time.monotonic()<deadline:
                    root.update()
                    time.sleep(.05)
                assert ui.info is not None, ui.status.get()
                assert 'Video' in ui.details.get()
                assert not ui.split_button.instate(['disabled'])
                # Exercise a real job through the GUI and verify that controls
                # cannot be edited until it finishes; use a fast unchanged copy.
                ui.dest=base/'ui-out'
                ui.start_job()
                assert ui.busy
                assert all(w.instate(['disabled']) for w in
                           (ui.browse,ui.entry,ui.preset,ui.folder,*ui.mode_buttons))
                assert not ui.stop.instate(['disabled'])
                deadline=time.monotonic()+15
                while ui.busy and time.monotonic()<deadline:
                    root.update()
                    time.sleep(.05)
                assert not ui.busy and ui.last is not None, ui.status.get()
                assert not ui.entry.instate(['disabled'])
                assert ui.stop.instate(['disabled'])
                assert not ui.openbtn.instate(['disabled'])

            finally:
                if ui is not None: ui.inspect_cancel.set()
                root.destroy()
            unchanged=process(jpeg,base/'out',19.5,'Smart',cancel)
            assert len(unchanged)==1 and unchanged[0].read_bytes()==jpeg.read_bytes()
            large=base/'large photo.jpg'
            run([tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=1920x1080','-vf','noise=alls=40:allf=t','-frames:v','1','-q:v','1','-update','1',str(large)],cancel)
            optimized=process(large,base/'out',.1,'Compress',cancel)
            assert large.stat().st_size>100000
            assert len(optimized)==1 and 0<optimized[0].stat().st_size<=100000
            assert probe(optimized[0],cancel).image=='jpeg'
            result.update(passed=True,single_bytes=one[0].stat().st_size,split_bytes=[p.stat().st_size for p in many],audio_bytes=audio_one[0].stat().st_size,audio_split_bytes=[p.stat().st_size for p in audio_many],jpeg_unchanged=True,selection_preview=True,processing_controls_locked=True,jpeg_bytes=optimized[0].stat().st_size,ffmpeg=tool('ffmpeg'),ffprobe=tool('ffprobe'))
    except BaseException:
        result['error']=traceback.format_exc()
    report.write_text(json.dumps(result,indent=2),encoding='utf-8')
    return 0 if result['passed'] else 1
