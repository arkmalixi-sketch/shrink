"""Media regression tests for release candidates; use generated media only."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from engine import DEFAULT_MB, Cancelled, ProcessingError, probe, process, tool


def generate(path, *args):
    subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-y", *args,
                    str(path)], check=True, timeout=90)


def video_stream(path):
    data = subprocess.check_output([tool("ffprobe"), "-v", "error",
                                    "-select_streams", "v:0", "-show_streams",
                                    "-of", "json", str(path)], timeout=30)
    return json.loads(data)["streams"][0]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class ReleaseRegressionTest(unittest.TestCase):
    def test_discord_default_on_oversize_video(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "large recording.avi"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                     "-t", "4", "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-an")
            limit = int(DEFAULT_MB * 1_000_000)
            self.assertGreater(src.stat().st_size, limit)
            before = digest(src)
            result = process(src, base / "output files")
            self.assertEqual(len(result), 1)
            self.assertLessEqual(result[0].stat().st_size, limit)
            self.assertEqual(video_stream(result[0])["codec_name"], "h264")
            self.assertAlmostEqual(probe(result[0], threading.Event()).duration,
                                   4, delta=.15)
            self.assertEqual(digest(src), before)

    def test_portrait_silent_unicode_filename(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "縦 video café.mov"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24",
                     "-t", "3", "-c:v", "libx264", "-preset", "ultrafast",
                     "-crf", "15", "-an")
            result = process(src, base / "résultats 日本", .35, "Compress")
            self.assertEqual(len(result), 1)
            self.assertLessEqual(result[0].stat().st_size, 350_000)
            stream = video_stream(result[0])
            self.assertAlmostEqual(stream["width"] / stream["height"], 9 / 16,
                                   delta=.02)
            self.assertFalse(probe(result[0], threading.Event()).audio)

    def test_smart_split_preserves_audio_and_duration(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "recording.mkv"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                     "-f", "lavfi", "-i", "sine=frequency=440",
                     "-t", "5", "-c:v", "libx264", "-preset", "ultrafast",
                     "-crf", "15", "-c:a", "aac")
            out = base / "out"
            result = process(src, out, .25, "Smart")
            self.assertGreater(len(result), 1)
            self.assertTrue(all(0 < p.stat().st_size <= 250_000 for p in result))
            self.assertTrue(all(p.name.endswith(f"_part_{i:03}.mp4")
                                for i, p in enumerate(result, 1)))
            infos = [probe(p, threading.Event()) for p in result]
            self.assertTrue(all(info.audio for info in infos))
            self.assertAlmostEqual(sum(info.duration for info in infos), 5, delta=.5)
            self.assertEqual(len(list(out.iterdir())), 1)

    def test_cancel_after_first_clip_removes_only_current_job(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "source.mp4"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                     "-t", "3", "-c:v", "libx264", "-preset", "ultrafast",
                     "-crf", "15", "-an")
            before = digest(src)
            out = base / "out"
            prior = out / "prior-job"
            prior.mkdir(parents=True)
            keep = prior / "keep.txt"
            keep.write_text("existing output")
            cancel = threading.Event()
            def report(message):
                if message.startswith("Clip 2 of"):
                    cancel.set()
            with self.assertRaises(Cancelled):
                process(src, out, .2, "Split", cancel, report)
            self.assertEqual(list(out.iterdir()), [prior])
            self.assertEqual(keep.read_text(), "existing output")
            self.assertEqual(digest(src), before)

    def test_bad_input_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "broken.mp4"
            src.write_bytes(b"not a video")
            with self.assertRaises(ProcessingError):
                process(src, base / "out")
            self.assertFalse((base / "out").exists())
            self.assertEqual(src.read_bytes(), b"not a video")


if __name__ == "__main__":
    unittest.main()
