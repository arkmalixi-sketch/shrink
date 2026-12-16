"""Audio-only size, format and preservation checks using synthetic WAV inputs."""
from pathlib import Path
import tempfile
import threading
import unittest

from engine import DEFAULT_MB, Cancelled, probe, process
from test_release_regression import digest, generate


class AudioTest(unittest.TestCase):
    def test_large_wav_under_discord_default(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "music master café.wav"
            generate(src, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                     "-t", "75", "-ac", "2", "-c:a", "pcm_s24le")
            self.assertGreater(src.stat().st_size, int(DEFAULT_MB * 1_000_000))
            before = digest(src)
            result = process(src, base / "output")
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0].suffix, ".m4a")
            self.assertLessEqual(result[0].stat().st_size, int(DEFAULT_MB * 1_000_000))
            info = probe(result[0], threading.Event())
            self.assertTrue(info.audio)
            self.assertFalse(info.video)
            self.assertEqual(info.channels, 2)
            self.assertAlmostEqual(info.duration, 75, delta=.2)
            self.assertEqual(digest(src), before)

    def test_smart_splits_long_audio_and_cancel_cleans_up(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "mono.wav"
            generate(src, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                     "-t", "12", "-c:a", "pcm_s16le")
            out = base / "output"
            result = process(src, out, .1, "Smart")
            self.assertGreater(len(result), 1)
            infos = [probe(p, threading.Event()) for p in result]
            self.assertTrue(all(x.audio and not x.video and x.channels == 1 for x in infos))
            self.assertTrue(all(p.suffix == ".m4a" and 0 < p.stat().st_size <= 100_000 for p in result))
            self.assertAlmostEqual(sum(x.duration for x in infos), 12, delta=.3)
            prior = list(out.iterdir())
            cancel = threading.Event()
            def report(message):
                if message.startswith("Clip 2 of"):
                    cancel.set()
            with self.assertRaises(Cancelled):
                process(src, out, .1, "Split", cancel, report)
            self.assertEqual(list(out.iterdir()), prior)

if __name__ == "__main__":
    unittest.main()
