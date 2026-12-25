#!/bin/bash
# Full rebuild: voice + sound -> frames -> mp4
set -e; cd "$(dirname "$0")"; python3 audio.py; rm -rf build/frames; node render.cjs
ffmpeg -v error -y -framerate 30 -i build/frames/%05d.jpg -i build/mix.wav -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -af loudnorm=I=-14:TP=-1.5 -ar 48000 -shortest -movflags +faststart safe-pilot.mp4
cp build/subtitles.srt safe-pilot.srt; echo DONE
