# Shrink by arky

**Small files. Big moments.**

Local-first desktop image, audio and video compression and splitting for Discord and other size-limited services. Development preview v0.2.0-dev. No network calls, accounts, uploads, or background services.

## Features
- Browse or drag in a JPEG, PNG, audio or video file (drag-and-drop requires tkinterdnd2).
- Discord Free preset: 19.5 decimal MB, below its documented 20 MB maximum as of December 2026. [Discord file attachment FAQ](https://support.discord.com/hc/en-us/articles/25444343291031-File-Attachments-FAQ). Custom targets from 0.1 to 1000 MB.
- Smart keeps compatible inputs that already fit or chooses compression/splitting based on size and bitrate; Compress produces one output; Split encodes independent, sequential audio/video clips. Images cannot be split.
- Two-pass H.264/AAC MP4 encoding with adaptive resolution and retry on size overflow. Each output is probed and measured before success. Processing failures and cancellations remove the job's incomplete outputs. Original files are not changed.
- Static JPEG and PNG images are optimized to the selected size; images that already fit are copied byte-for-byte in Smart or Compress mode. Images are never sent to the video encoder. PNG optimization can reduce dimensions while retaining transparency.
- Audio-only files (WAV, MP3, FLAC, M4A, etc.) export as AAC-LC M4A listening copies with automatic splitting and the same size verification. Originals stay untouched.
- Detected media type, file size, dimensions and duration before processing; Smart previews the actual number of planned clips or an unchanged copy.
- Output folder picker, cancel control, background encoding, and a result summary.
- On macOS, if Photos supplies a JPEG instead of a video during drag-and-drop, export the actual video to Finder first. Shrink cannot recover a video from a JPEG-only drop.

## Run from source (developers)

Python 3.11–3.13 with Tk and FFmpeg/FFprobe on PATH or in the project's `bin` folder are required. FFmpeg must support libx264 and AAC.

```sh
python -m pip install -r requirements-build.txt
python app.py
python -m unittest discover -s tests -v
```

## Automated portable development builds

The [Portable development builds](https://github.com/arkmalixi-sketch/shrink/actions/workflows/portable.yml) workflow builds Windows x64, macOS Apple Silicon and macOS Intel packages. It builds FFmpeg and x264 from pinned source, retains source archives and build notices, packages the Python/Tk runtime and verifies the extracted application with its bundled media tools and a synthetic clip. Successful jobs upload temporary ZIP artifacts (GitHub login may be required). These are development builds, not a public release. Real clean-machine and signing checks plus a license review remain required before publishing Releases.

## Preparing a public preview

After a successful portable build, follow the [release checklist](RELEASE-CHECKLIST.md) and run **Prepare preview release draft** from Actions with the build run ID and an unused preview tag. It verifies the packaged video/audio/image test reports, executable architectures, runtime inventory and file hashes, checks all three ZIPs for required files, generates SHA-256 checksums, and attaches the results to a draft release targeting the tested commit. Publishing is deliberately manual after the license and clean-machine checks.

The source regression suite uses locally generated media and covers the 19.5 MB target with an oversized recording, portrait and silent inputs, Unicode filenames, automatic splitting with audio and duration checks, cancellation cleanup, invalid input, WAV conversion, JPEG byte-for-byte copying and compression, PNG transparency, and animated-image rejection. Run it with the unittest command above.

## Portable release packages (maintainers)

Build separately on Windows x64, macOS Apple Silicon and macOS Intel. Python and the build dependencies are developer-only; the resulting app bundle includes the runtime. Use standalone FFmpeg and FFprobe executables built for that platform, with all required codecs, and test them on a clean system. Do not ship a dynamically linked build unless its required non-system libraries are correctly packaged too.

```sh
python build_portable.py --ffmpeg-dir /path/to/bin --notices-dir /path/to/third-party-notices
```

This produces a ZIP in `release/`. Windows users extract the ZIP and run Shrink.exe; Mac users extract and open Shrink.app. The Windows distribution is a portable folder, not a single-file executable; users must retain the bundled files. The macOS ZIP preserves bundle symlinks. Builds are unsigned until signing/notarization is configured. Users should not bypass OS security policies.

No FFmpeg binaries are included in this source repository. The packager must verify that the precise FFmpeg build is redistributable and supply its license notices and corresponding source (including build configuration and relevant third-party sources), making that source available alongside the distributed binaries as required. A build that contains libx264 will generally be GPL-enabled; the MIT license here covers Shrink's own code only. See [FFmpeg legal considerations](https://ffmpeg.org/legal.html). The packager records exact staged runtime files and hashes, installed build-component versions, and available license notices in Third-party-notices/runtime-inventory.json. Missing notices are flagged; this inventory is not legal compliance. Review the license of every bundled dependency before publishing. Automated packaged-app tests do not replace testing on independently provisioned Windows and macOS devices.

## Current scope and limitations
- First video/audio stream, SDR-oriented video conversion; not an archival or lossless tool. Audio outputs are lossy listening copies; retain the original WAV or other master. Smart copies compatible under-limit inputs unchanged; Compress re-encodes audio/video. Splitting aims to retain more usable quality but is not lossless. HDR, surround sound, subtitles, multiple tracks and variable-frame-rate edge cases require further testing.
- The size limit is guaranteed only for successful verified outputs. Extremely small targets or very large jobs can fail with a message; originals remain intact.
- One input per job; no batch queue, hardware acceleration, document compression, or animated image support yet. Output quality depends on target and duration.
- GUI and encoder tests are development checks, not clean-machine portability validation. GitHub Actions runs cross-platform smoke tests; public releases require separately built, licensed, and validated portable bundles.

## License
MIT for Shrink source (see LICENSE). Bundled components retain their respective licenses.
