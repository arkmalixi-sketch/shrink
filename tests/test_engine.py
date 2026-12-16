import tempfile, unittest, subprocess, threading
from pathlib import Path
from engine import process, probe, tool, Cancelled, ProcessingError, video_budget
class EngineTest(unittest.TestCase):
    def test_bitrate_budget(self):
        video, audio = video_budget(19_500_000, 120, True)
        self.assertGreater(video, 0)
        self.assertGreater(audio, 0)
        self.assertLess(video + audio, 19_500_000 * 8 / 120)
    def test_compression_split_and_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); src=base/'test input.mp4'; out=base/'out'
            subprocess.run([tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=640x360:rate=24','-f','lavfi','-i','sine=frequency=440','-t','6','-c:v','libx264','-preset','ultrafast','-crf','15','-c:a','aac',str(src)],check=True)
            original=src.read_bytes(); cancel=threading.Event()
            single=process(src,out,.35,'Compress',cancel)
            self.assertEqual(len(single),1); self.assertLessEqual(single[0].stat().st_size,350000)
            self.assertAlmostEqual(probe(single[0],cancel).duration,6,delta=.2)
            split=process(src,out,.2,'Split',cancel)
            self.assertGreater(len(split),1)
            self.assertTrue(all(p.stat().st_size<=200000 for p in split))
            self.assertAlmostEqual(sum(probe(p,cancel).duration for p in split),6,delta=.4)
            self.assertEqual(src.read_bytes(),original)
            cancel.set()
            with self.assertRaises(Cancelled): process(src,out,.2,'Split',cancel)
            with self.assertRaises(ProcessingError): process(src,out,float('nan'))
if __name__=='__main__': unittest.main()
