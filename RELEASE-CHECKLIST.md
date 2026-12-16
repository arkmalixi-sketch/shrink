# Portable release checklist

## Automated gate
- [ ] All three jobs in **Portable development builds** pass on the same main-branch commit.
- [ ] Each extracted application successfully opens its GUI and passes video/audio/image and processing-control tests using its own FFmpeg and FFprobe.
- [ ] Download the three artifacts and check actual ZIP size, executable architecture, inventory coverage, and hashes before advertising a lightweight download.
- [ ] Run **Prepare preview release draft** with the successful build's run ID and a new preview tag. This workflow verifies the three artifacts, creates checksums, and attaches them to an unpublished draft linked to the exact build commit.

## Maintainer verification before publishing
- [ ] Test each extracted package on a clean Windows x64, Apple Silicon Mac, and Intel Mac (no separately installed Python, Tcl/Tk, or FFmpeg).
- [ ] Test MP4, MOV, MKV, portrait video, long video, cancel, Unicode filenames, and paths containing spaces. Test drag-and-drop and playback in Discord.
- [ ] Compare package size, disk usage, startup time, and compression quality with the development goals; document the measured values.
- [ ] Review each Third-party-notices/runtime-inventory.json (including missing_build_notices and the bundled manifest). Confirm the exact FFmpeg, x264, Python, Tcl/Tk, TkDND, PyInstaller, native runtime and other bundled dependency notices, corresponding source obligations and applicable codec/patent considerations. Preserve required source, notices and build recipes alongside distributed binaries. See https://ffmpeg.org/legal.html and the exact component licenses. Automated checks do not establish legal compliance.
- [ ] Check Windows SmartScreen and macOS Gatekeeper on downloaded ZIPs. Document signing status; do not ask users to disable security protection.
- [ ] Confirm the SHA-256 hashes and release notes. Publish as a prerelease only after the above checks.

The automation never publishes a release by itself. Do not use development artifacts as a public stable release.
