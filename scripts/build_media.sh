#!/usr/bin/env bash
# Build only the required external codec; avoid implicit third-party dependencies.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$root/.media-build"
prefix="$work/prefix"
notices="$work/notices"
ffver=8.1.4
xrev=0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee
mkdir -p "$work" "$prefix" "$notices"
cd "$work"
jobs=3
if [[ "$(uname -s)" == Darwin ]]; then
  export MACOSX_DEPLOYMENT_TARGET=12.0
fi
curl --fail --location --retry 3 "https://ffmpeg.org/releases/ffmpeg-$ffver.tar.xz" -o "$notices/ffmpeg-$ffver.tar.xz"
curl --fail --location --retry 3 "https://ffmpeg.org/releases/ffmpeg-$ffver.tar.xz.asc" -o "$notices/ffmpeg-$ffver.tar.xz.asc"
curl --fail --location --retry 3 https://ffmpeg.org/ffmpeg-devel.asc -o "$work/ffmpeg-key.asc"
export GNUPGHOME="$work/gnupg"
mkdir -p "$GNUPGHOME"; chmod 700 "$GNUPGHOME"
gpg --batch --import "$work/ffmpeg-key.asc"
gpg --batch --with-colons --fingerprint FCF986EA15E6E293A5644F10B4322F04D67658D8 | grep -q 'FCF986EA15E6E293A5644F10B4322F04D67658D8'
gpg --batch --status-fd 1 --verify "$notices/ffmpeg-$ffver.tar.xz.asc" "$notices/ffmpeg-$ffver.tar.xz" > "$notices/ffmpeg-signature.txt"
grep -E '^\[GNUPG:\] VALIDSIG .*FCF986EA15E6E293A5644F10B4322F04D67658D8' "$notices/ffmpeg-signature.txt"
git init x264
git -C x264 remote add origin https://code.videolan.org/videolan/x264.git
git -C x264 fetch --depth 1 origin "$xrev"
git -C x264 checkout --detach FETCH_HEAD
test "$(git -C x264 rev-parse HEAD)" = "$xrev"
git -C x264 archive --format=tar.gz --prefix=x264/ -o "$notices/x264-$xrev.tar.gz" HEAD
cp x264/COPYING "$notices/x264-COPYING"
tar -xf "$notices/ffmpeg-$ffver.tar.xz"
cp "ffmpeg-$ffver"/COPYING* "$notices/"
cp "$root/scripts/build_media.sh" "$notices/build_media.sh"
(
  cd x264
  ./configure --prefix="$prefix" --enable-static --disable-cli --disable-opencl --enable-pic
  make -j"$jobs"
  make install
  cp config.mak "$notices/x264-config.mak"
) 2>&1 | tee "$notices/x264-build.log"
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig"
export PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig"
# Keep the array nonempty: macOS ships Bash 3.2, where an empty array
# expansion under set -u can fail with "unbound variable".
ffargs=(--prefix="$prefix" --disable-autodetect --enable-gpl --enable-libx264 --enable-static --disable-shared --disable-doc --disable-ffplay --pkg-config-flags=--static)
if [[ -n "${MSYSTEM:-}" ]]; then
  ffargs+=(--extra-ldflags=-static)
fi
(
  cd "ffmpeg-$ffver"
  ./configure "${ffargs[@]}"
  make -j"$jobs"
  make install
  cp ffbuild/config.mak "$notices/ffmpeg-config.mak"
) 2>&1 | tee "$notices/ffmpeg-build.log"
"$prefix/bin/ffmpeg" -version > "$notices/ffmpeg-version.txt"
"$prefix/bin/ffmpeg" -L > "$notices/ffmpeg-license.txt"
"$prefix/bin/ffprobe" -version > "$notices/ffprobe-version.txt"
if [[ -n "${MSYSTEM:-}" ]]; then
  for binary in "$prefix/bin/ffmpeg.exe" "$prefix/bin/ffprobe.exe"; do
    objdump -p "$binary" | grep 'DLL Name' | tee -a "$notices/runtime-dependencies.txt"
    if objdump -p "$binary" | grep -Ei 'DLL Name: (libgcc|libstdc|libwinpthread|msys|libx264|avcodec|avformat|avutil|swscale|swresample|avfilter|avdevice)'; then
      echo "Non-system DLL detected; refusing to package"; exit 1
    fi
  done
else
  for binary in "$prefix/bin/ffmpeg" "$prefix/bin/ffprobe"; do
    otool -L "$binary" | tee -a "$notices/runtime-dependencies.txt"
    if otool -L "$binary" | tail -n +2 | grep -vE '^[[:space:]]+(/usr/lib/|/System/Library/)'; then
      echo "Non-system dylib detected; refusing to package"; exit 1
    fi
  done
fi
cat > "$notices/README.txt" <<'EOF'
FFmpeg and x264 are separate GPL-licensed programs/libraries bundled with
Shrink. The exact upstream source archives, build script, configuration,
version information, license texts and dependency report are in this folder.
Shrink's own source is MIT licensed. See https://ffmpeg.org/legal.html and
https://code.videolan.org/videolan/x264 for upstream project information.
Development artifacts are not an approved public release; review all bundled
dependencies, corresponding source and applicable license obligations first.
EOF
