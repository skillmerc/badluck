#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Make the video from the recordings, the title, the figure of the README and the end. Usage: make.sh <directory with
# the .cast files> <out.mp4>. Needs agg, ffmpeg and rsvg-convert.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
casts=$(realpath "$1") out=$(realpath "$2")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"

clip() { # name, seconds or nothing, what ffmpeg reads
  local name=$1 seconds=$2
  shift 2
  ffmpeg -v error "$@" ${seconds:+-t "$seconds"} -r 30 -pix_fmt yuv420p -c:v libx264 -crf 20 -an \
    -vf "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=${colour:-0xfcfbf8},setsar=1" \
    "$name.mp4"
  echo "file '$name.mp4'" >> list
}

still() { # name, seconds, svg
  rsvg-convert -w 1800 --background-color "#fcfbf8" "$3" -o "$1.png"
  clip "$1" "$2" -loop 1 -i "$1.png"
}

terminal() { # name
  python3 "$here/cut.py" < "$casts/$1.cast" > "$1.cast"
  agg --font-family "DejaVu Sans Mono" --font-size 26 --theme github-dark --fps-cap 30 --idle-time-limit 10 \
    --last-frame-duration 3 "$1.cast" "$1.gif"
  colour=0x171b21 clip "$1" "" -i "$1.gif"
}

still title 4 "$here/title.svg"
terminal mkdir
still figure 14 "$here/../../docs/futures.svg"
terminal sqlite
terminal postgres
still end 5 "$here/end.svg"
ffmpeg -v error -y -f concat -i list -c copy -movflags +faststart "$out"
seconds=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$out")
echo "$out: $seconds s, $(du -h "$out" | cut -f 1)"
[ "${seconds%.*}" -lt 180 ]
