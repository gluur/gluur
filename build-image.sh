#!/bin/sh
# Makes the SD card image of a Gluur device.
#
#   build-image.sh INPUTS DEVICE [FOLDER]
#   build-image.sh --test INPUTS OUTPUT.img
#
# The first form writes gluur-DEVICE-VERSION.img in FOLDER (default: out). The
# version comes from the Git tag, such as v0.1.0.
#
# DEVICE is sg2002 or picokvm. README.md says what INPUTS holds. --test takes stand-ins for the files that
# cannot be here, and marks the image as one that does not start.
# Needs Python 3.9 and e2fsprogs. No root rights; nothing is mounted.
set -eu
[ "${2:-}" != picokvm ] || exec python3 -I "$(dirname "$0")/lib/rv1106.py" "$@"
exec python3 -I "$(dirname "$0")/lib/image.py" "$@"
