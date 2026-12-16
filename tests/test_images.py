"""Regression coverage for static images and unchanged compatible files."""
from pathlib import Path
import tempfile
import threading
import unittest
from engine import probe, process, ProcessingError
from test_release_regression import digest, generate, video_stream


class ImageTest(unittest.TestCase):
    def test_small_jpeg_is_copied_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "portrait café.jpeg"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=640x480",
                     "-frames:v", "1", "-q:v", "2", "-update", "1")
            before = digest(src)
            out = process(src, base / "Movies")
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0].suffix, ".jpeg")
            self.assertTrue(out[0].stem.endswith("_ready"))
            self.assertEqual(digest(out[0]), before)
            self.assertEqual(digest(src), before)
            self.assertEqual(probe(out[0], threading.Event()).image, "jpeg")

    def test_oversized_jpeg_compresses_to_smaller_image(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "photo.jpg"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=1920x1080",
                     "-vf", "noise=alls=40:allf=t", "-frames:v", "1",
                     "-q:v", "1", "-update", "1")
            before = digest(src)
            self.assertGreater(src.stat().st_size, 100_000)
            out = process(src, base / "out", .1, "Compress")[0]
            self.assertLessEqual(out.stat().st_size, 100_000)
            info = probe(out, threading.Event())
            self.assertEqual(info.image, "jpeg")
            self.assertAlmostEqual(info.width/info.height, 16/9, delta=.03)
            self.assertEqual(digest(src), before)

    def test_png_optimization_retains_alpha_and_aspect(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "transparent.png"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=960x640",
                     "-vf", "noise=alls=40:allf=t,format=rgba,colorchannelmixer=aa=0.4",
                     "-frames:v", "1", "-c:v", "png", "-update", "1")
            before = digest(src)
            self.assertGreater(src.stat().st_size, 100_000)
            out = process(src, base / "out", .1, "Smart")[0]
            self.assertLessEqual(out.stat().st_size, 100_000)
            info = probe(out, threading.Event())
            self.assertEqual(info.image, "png")
            self.assertAlmostEqual(info.width/info.height, 1.5, delta=.04)
            self.assertIn(video_stream(out)["pix_fmt"], {"rgba", "rgba64be", "ya8", "ya16be"})
            self.assertEqual(digest(src), before)
            with self.assertRaisesRegex(ProcessingError, "Images cannot be split"):
                process(src, base / "out", .1, "Split")

    def test_compatible_mp4_smart_copy(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "short.mp4"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24",
                     "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an")
            result = process(src, base / "out")[0]
            self.assertEqual(digest(result), digest(src))
            self.assertTrue(result.stem.endswith("_ready"))

    def test_animated_gif_refuses_instead_of_flattening(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            src = base / "animated.gif"
            generate(src, "-f", "lavfi", "-i", "testsrc2=size=64x64:rate=5",
                     "-t", "1")
            with self.assertRaisesRegex(ProcessingError, "animated images"):
                process(src, base / "out")
            self.assertFalse((base / "out").exists())


if __name__ == "__main__":
    unittest.main()
