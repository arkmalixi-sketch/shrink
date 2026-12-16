"""Record the runtime actually staged by the portable packager.

This is mechanical evidence for human license review, not a compliance verdict.
"""
from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import json
import platform
import shutil
import sys
import sysconfig
from pathlib import Path

DISTRIBUTIONS = ("pyinstaller", "pyinstaller-hooks-contrib", "tkinterdnd2", "setuptools")


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def is_notice(path: Path) -> bool:
    name = path.name.casefold()
    return (name.startswith(("license", "copying", "copyright", "notice", "authors"))
            or "licenses" in {part.casefold() for part in path.parts})


def write_inventory(stage: Path, bundle: Path) -> Path:
    directory = stage / "Third-party-notices" / "runtime"
    directory.mkdir(parents=True, exist_ok=False)
    notices = []

    def collect(source: Path, component: str, filename: str) -> None:
        if not source.is_file() or source.stat().st_size == 0:
            return
        dest = directory / component / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        notices.append({"component": component,
                        "path": dest.relative_to(stage).as_posix(),
                        "sha256": digest(dest)})

    components = {"python": platform.python_version()}
    # Official Python distributions place the license at different locations.
    # Only use files from the interpreter that actually built this bundle.
    python_dirs = [Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))]
    for parent in python_dirs:
        candidates = [parent / n for n in ("LICENSE.txt", "LICENSE", "LICENSE.md")]
        found = next((p for p in candidates if p.is_file()), None)
        if found:
            collect(found, "python", found.name)
            break

    for name in DISTRIBUTIONS:
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            components[name] = None
            continue
        components[name] = dist.version
        for i, relative in enumerate(dist.files or []):
            path = Path(str(relative))
            if ".." not in path.parts and is_notice(path):
                collect(Path(dist.locate_file(relative)), name, f"{i:04d}-{path.name}")

    # Preserve notices that are already shipped inside the app, including any
    # native Tcl/Tk license files and vendored distribution license metadata.
    files = []
    for path in sorted(bundle.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(stage)
        files.append({"path": rel.as_posix(), "bytes": path.stat().st_size,
                      "sha256": digest(path)})
        if is_notice(rel):
            collect(path, "bundled", f"{len(files):05d}-{path.name}")

    collected = {item["component"] for item in notices}
    record = {
        "schema": 1,
        "platform": platform.system(),
        "machine": platform.machine(),
        "build_components": components,
        "bundle_files": files,
        "collected_notices": notices,
        "missing_build_notices": sorted(name for name in components
                                       if name not in collected),
        "review_required": True,
        "review_note": (
            "Build-tool metadata and package files are evidence, not a full "
            "dependency or licensing determination. Review Python and its "
            "native libraries (Tcl/Tk, TkDND, OpenSSL, compression libraries, "
            "Windows runtime and others), bundled distributions and exact "
            "media-engine sources/terms. Missing notices require resolution "
            "before publication. Build-tool presence alone does not imply bundling."
        ),
    }
    out = stage / "Third-party-notices" / "runtime-inventory.json"
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return out
