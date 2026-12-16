"""Create an unpublished Shrink preview from one successful portable CI run."""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
import struct
import stat
from pathlib import Path
from zipfile import ZipFile

PLATFORMS = {
    "windows-x64": ("Windows-x64", "Shrink/Shrink.exe", ".exe"),
    "macos-arm64": ("macOS-AppleSilicon", "Shrink.app/Contents/MacOS/Shrink", ""),
    "macos-intel": ("macOS-Intel", "Shrink.app/Contents/MacOS/Shrink", ""),
}

def gh(*args: str) -> str:
    return subprocess.check_output(["gh", *args], text=True).strip()

def check_package(archive: Path, report: Path, platform: str) -> None:
    name, entry, suffix = PLATFORMS[platform]
    result = json.loads(report.read_text(encoding="utf-8-sig"))
    if result.get("passed") is not True:
        raise ValueError(f"{name}: packaged app self-test did not pass")
    def fits(value, limit):
        return type(value) is int and 0 < value <= limit

    def split_fits(values, limit):
        return isinstance(values, list) and len(values) > 1 and all(
            fits(n, limit) for n in values)

    if not (fits(result.get("single_bytes"), 350000)
            and split_fits(result.get("split_bytes"), 200000)
            and fits(result.get("audio_bytes"), 200000)
            and split_fits(result.get("audio_split_bytes"), 100000)
            and fits(result.get("jpeg_bytes"), 100000)
            and result.get("jpeg_unchanged") is True
            and result.get("selection_preview") is True
            and result.get("processing_controls_locked") is True):
        raise ValueError(f"{name}: incomplete or incorrect media/UI verification")
    with ZipFile(archive) as z:
        names = set(z.namelist())
        if len(names) != len(z.infolist()):
            raise ValueError(f"{name}: duplicate ZIP entries")
        missing = []
        for required in (entry, "LICENSE.txt", "README.txt",
                         "Third-party-notices/x264-COPYING",
                         "Third-party-notices/build_media.sh",
                         "Third-party-notices/ffmpeg-license.txt",
                         "Third-party-notices/ffmpeg-version.txt",
                         "Third-party-notices/runtime-dependencies.txt",
                         "Third-party-notices/runtime-inventory.json"):
            if required not in names:
                missing.append(required)
        for tool in ("ffmpeg", "ffprobe"):
            if not any(p.endswith("/bin/" + tool + suffix) for p in names):
                missing.append(tool + suffix)
        for prefix, extension in (("ffmpeg-", ".tar.xz"), ("x264-", ".tar.gz")):
            if not any(p.startswith("Third-party-notices/" + prefix) and p.endswith(extension) for p in names):
                missing.append(prefix + "source archive")
        if missing:
            raise ValueError(f"{name}: incomplete package: {', '.join(missing)}")
        bad = z.testzip()
        if bad:
            raise ValueError(f"{name}: corrupt ZIP member {bad}")
        executable = z.read(entry)
        if platform == "windows-x64":
            if len(executable) < 64 or executable[:2] != b"MZ":
                raise ValueError(f"{name}: invalid PE header")
            offset = struct.unpack_from("<I", executable, 0x3c)[0]
            if executable[offset:offset + 6] != b"PE\0\0\x64\x86":
                raise ValueError(f"{name}: expected an AMD64 executable")
        else:
            header = bytes.fromhex("cffaedfe0c000001" if platform == "macos-arm64"
                                   else "cffaedfe07000001")
            if executable[:8] != header or not (z.getinfo(entry).external_attr >> 16) & 0o111:
                raise ValueError(f"{name}: incorrect Mach-O architecture or permissions")
        manifest = json.loads(z.read("Third-party-notices/runtime-inventory.json"))
        if manifest.get("schema") != 1 or manifest.get("review_required") is not True:
            raise ValueError(f"{name}: invalid runtime inventory")
        bundle_prefix = entry.split("/", 1)[0] + "/"
        files = manifest.get("bundle_files", [])
        notices = manifest.get("collected_notices", [])
        if not files or not notices or entry not in {f["path"] for f in files}:
            raise ValueError(f"{name}: incomplete runtime inventory")
        archived_files = {i.filename for i in z.infolist()
                          if i.filename.startswith(bundle_prefix) and not i.is_dir()
                          and not stat.S_ISLNK(i.external_attr >> 16)}
        if archived_files != {f["path"] for f in files}:
            raise ValueError(f"{name}: runtime inventory does not cover the complete bundle")
        for records, prefix in ((files, bundle_prefix),
                                (notices, "Third-party-notices/runtime/")):
            seen = set()
            for item in records:
                path = item["path"]
                if path in seen or not path.startswith(prefix) or path not in names:
                    raise ValueError(f"{name}: invalid inventory entry {path}")
                seen.add(path)
                info = z.getinfo(path)
                if info.is_dir() or ("bytes" in item and item["bytes"] != info.file_size):
                    raise ValueError(f"{name}: wrong inventory size for {path}")
                with z.open(info) as f:
                    actual = hashlib.file_digest(f, "sha256").hexdigest()
                if actual != item["sha256"]:
                    raise ValueError(f"{name}: wrong inventory hash for {path}")
        # This workflow creates only a private draft. Missing notices still need
        # resolution by a human before publication, not an automated assertion.
        if manifest.get("missing_build_notices"):
            print(f"{name}: review missing build notices: "
                  + ", ".join(manifest["missing_build_notices"]))


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = os.environ["BUILD_RUN_ID"]
    tag = os.environ["RELEASE_TAG"]
    if not re.fullmatch(r"[1-9][0-9]*", run_id):
        raise ValueError("Enter a numeric Actions run ID")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-preview\.[1-9][0-9]*", tag):
        raise ValueError("Use a preview tag, for example v0.2.0-preview.1")
    run = json.loads(gh("api", f"repos/{repo}/actions/runs/{run_id}"))
    if (run["status"] != "completed" or run["conclusion"] != "success"
            or run["path"].split("@")[0] != ".github/workflows/portable.yml"
            or run["head_branch"] != "main"
            or run["head_repository"]["full_name"].lower() != repo.lower()
            or run["event"] not in {"push", "workflow_dispatch"}):
        raise ValueError("Choose a successful portable build from this repository's main branch")
    commit = run["head_sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid build commit")
    # No release may refer to a different commit via an already-existing tag.
    tags = json.loads(gh("api", f"repos/{repo}/git/matching-refs/tags/{tag}"))
    if any(ref["ref"] == "refs/tags/" + tag for ref in tags):
        raise ValueError("That tag already exists; choose a new preview tag")
    release_dir = Path("draft-assets")
    release_dir.mkdir(exist_ok=False)
    hashes = []
    for platform, (name, _, _) in PLATFORMS.items():
        folder = Path("downloaded") / platform
        gh("run", "download", run_id, "--repo", repo,
           "--name", f"Shrink-{platform}-preview", "--dir", str(folder))
        zips = list(folder.rglob("*.zip"))
        if len(zips) != 1:
            raise ValueError(f"{name}: expected exactly one portable ZIP")
        check_package(zips[0], folder / "self-test.json", platform)
        dest = release_dir / f"Shrink-{tag}-{name}.zip"
        shutil.copy2(zips[0], dest)
        hashes.append(f"{sha256(dest)}  {dest.name}")
        print(f"Verified {dest.name}: {dest.stat().st_size / 1e6:.1f} MB")
    (release_dir / "SHA256SUMS.txt").write_text("\n".join(hashes) + "\n", encoding="utf-8")
    notes = f"""# Shrink by arky — {tag}

Unsigned development preview for Windows x64 and macOS (Apple Silicon / Intel).

Download the correct ZIP, extract it completely, then open Shrink.exe (Windows)
or Shrink.app (macOS). The application includes its runtime and media tools;
no Python or FFmpeg installation is needed. It works offline.

Automated packaged-app tests passed. Independent clean-machine testing,
code-signing/notarization, and third-party license review remain release gates.
Do not disable operating-system security features.

Build: https://github.com/{repo}/actions/runs/{run_id}
Source commit: {commit}
SHA-256 checksums, runtime file inventory and media-engine corresponding sources are included.
Review each runtime inventory for unresolved license notices before publication.

**Maintainer:** reviewed and tested packages only; publish this draft manually
after completing the release checklist.
"""
    Path("draft-notes.md").write_text(notes, encoding="utf-8")
    gh("release", "create", tag, *map(str, sorted(release_dir.iterdir())),
       "--repo", repo, "--target", commit, "--draft", "--prerelease",
       "--title", f"Shrink {tag}", "--notes-file", "draft-notes.md")
    print("Unpublished release draft created.")

if __name__ == "__main__":
    main()
