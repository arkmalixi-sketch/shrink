"""Create an unpublished Shrink preview from one successful portable CI run."""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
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
    clips = result.get("split_bytes", [])
    if not (0 < result.get("single_bytes", 0) <= 350000 and len(clips) > 1
            and all(0 < n <= 200000 for n in clips)):
        raise ValueError(f"{name}: incorrect size verification")
    with ZipFile(archive) as z:
        names = set(z.namelist())
        missing = []
        for required in (entry, "LICENSE.txt", "README.txt",
                         "Third-party-notices/x264-COPYING",
                         "Third-party-notices/build_media.sh",
                         "Third-party-notices/ffmpeg-license.txt",
                         "Third-party-notices/ffmpeg-version.txt",
                         "Third-party-notices/runtime-dependencies.txt"):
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
SHA-256 checksums and media-engine corresponding sources are included.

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
