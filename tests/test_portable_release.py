"""Release verifier tests with miniature synthetic archives (no downloads)."""
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from zipfile import ZipFile
from scripts.prepare_release import check_package
from runtime_inventory import write_inventory

REPORT = dict(passed=True, single_bytes=334078, split_bytes=[132537, 136440],
              audio_bytes=179729, audio_split_bytes=[64876, 64876],
              jpeg_unchanged=True, selection_preview=True, jpeg_bytes=42598,
              processing_controls_locked=True)


class PortableReleaseTest(TestCase):
    def make_zip(self, root, *, report=None, wrong_arch=False, wrong_hash=False, missing_record=False):
        stage = root / "stage"
        stage.mkdir()
        bundle = stage / "Shrink"
        bundle.mkdir()
        # Synthetic PE signature and machine type, not runnable executable code.
        pe = bytearray(80)
        pe[:2] = b"MZ"
        pe[60:64] = (64).to_bytes(4, "little")
        pe[64:70] = b"PE\0\0\x64\x86" if not wrong_arch else b"PE\0\0\x4c\x01"
        (bundle / "Shrink.exe").write_bytes(pe)
        (bundle / "bin").mkdir()
        (bundle / "bin" / "ffmpeg.exe").write_bytes(b"test")
        (bundle / "bin" / "ffprobe.exe").write_bytes(b"test")
        (bundle / "LICENSE.runtime").write_text("Synthetic notice")
        for name in ("LICENSE.txt", "README.txt"):
            (stage / name).write_text("test")
        notices = stage / "Third-party-notices"
        notices.mkdir()
        for name in ("x264-COPYING", "build_media.sh", "ffmpeg-license.txt",
                     "ffmpeg-version.txt", "runtime-dependencies.txt",
                     "ffmpeg-test.tar.xz", "x264-test.tar.gz"):
            (notices / name).write_text("test")
        inventory = write_inventory(stage, bundle)
        data = json.loads(inventory.read_text())
        self.assertTrue(data["review_required"])
        self.assertTrue(any(item["path"] == "Shrink/LICENSE.runtime"
                            for item in data["bundle_files"]))
        self.assertTrue(any(item["component"] == "bundled"
                            for item in data["collected_notices"]))
        if missing_record:
            data["bundle_files"] = [f for f in data["bundle_files"]
                                    if not f["path"].endswith("/ffprobe.exe")]
            inventory.write_text(json.dumps(data))
        if wrong_hash:
            (bundle / "bin" / "ffmpeg.exe").write_bytes(b"fake")
        archive = root / "portable.zip"
        with ZipFile(archive, "w") as z:
            for p in stage.rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(stage).as_posix())
        report_path = root / "report.json"
        report_path.write_text(json.dumps(report if report is not None else REPORT))
        return archive, report_path

    def test_valid_package(self):
        with tempfile.TemporaryDirectory() as d:
            archive, report = self.make_zip(Path(d))
            check_package(archive, report, "windows-x64")

    def test_wrong_architecture_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            archive, report = self.make_zip(Path(d), wrong_arch=True)
            with self.assertRaisesRegex(ValueError, "AMD64"):
                check_package(archive, report, "windows-x64")

    def test_modified_runtime_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            archive, report = self.make_zip(Path(d), wrong_hash=True)
            with self.assertRaisesRegex(ValueError, "inventory hash"):
                check_package(archive, report, "windows-x64")

    def test_incomplete_inventory_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            archive, report = self.make_zip(Path(d), missing_record=True)
            with self.assertRaisesRegex(ValueError, "complete bundle"):
                check_package(archive, report, "windows-x64")

    def test_incomplete_or_oversize_self_tests_rejected(self):
        # Exercise the gate before opening an archive.
        with tempfile.TemporaryDirectory() as d:
            report = Path(d) / "r.json"
            for change in ({"audio_bytes": 200001}, {"jpeg_unchanged": False},
                           {"audio_split_bytes": [1]}, {"processing_controls_locked": False}):
                report.write_text(json.dumps({**REPORT, **change}))
                with self.assertRaisesRegex(ValueError, "media/UI verification"):
                    check_package(Path(d) / "missing.zip", report, "windows-x64")
