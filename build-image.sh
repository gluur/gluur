#!/bin/sh
# Makes the SD card image of a Gluur device.
#
#   build-image.sh [--test] INPUTS OUTPUT.img
#
# README.md says what INPUTS holds. --test takes stand-ins for the files that
# cannot be here, and marks the image as one that does not start.
# Needs Python 3.9 and e2fsprogs. No root rights; nothing is mounted.
set -eu
exec python3 -I "$(dirname "$0")/lib/image.py" "$@"
