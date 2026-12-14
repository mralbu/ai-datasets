#!/usr/bin/env bash
# Records the site tour: one clip per storyboard (N-*.yml, in order), joined with
# crossfades into docs/demo/ai-datasets-demo.mp4. Needs shot-scraper and ffmpeg.
#
#   docs/demo/build.sh [site-url]    # default: the live site
#
# Each clip starts on an already loaded page. A clip ends by clicking the link to
# the next page with navigation blocked, so the crossfade never shows a half-drawn page.
set -euo pipefail

SITE="${1:-https://mralbu.github.io/ai-datasets}"
SITE="${SITE%/}"
XF=0.7 # crossfade length in seconds
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/ai-datasets-demo.mp4"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

clips=()
for yml in "$here"/[0-9]*.yml; do
  name="$(basename "$yml" .yml)"
  sed "s#{{SITE}}#$SITE#g" "$yml" > "$tmp/$name.yml"
  echo "Recording $name"
  shot-scraper video "$tmp/$name.yml" -o "$tmp/$name.webm" --silent
  clips+=("$tmp/$name.webm")
done

inputs=()
filter=""
for i in "${!clips[@]}"; do
  inputs+=(-i "${clips[$i]}")
  filter+="[$i:v]fps=30,settb=AVTB,format=yuv420p[v$i];"
done
prev="[v0]"
offset=0
for ((i = 1; i < ${#clips[@]}; i++)); do
  d="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "${clips[$((i - 1))]}")"
  offset="$(echo "$offset + $d - $XF" | bc)"
  filter+="${prev}[v$i]xfade=transition=fade:duration=$XF:offset=$offset[x$i];"
  prev="[x$i]"
done

ffmpeg -v error -y "${inputs[@]}" -filter_complex "${filter%;}" -map "$prev" \
  -c:v libx264 -crf 18 -preset slow -pix_fmt yuv420p -movflags +faststart "$out"
echo "Wrote $out ($(ffprobe -v error -show_entries format=duration -of csv=p=0 "$out")s)"
