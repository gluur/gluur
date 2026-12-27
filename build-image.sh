#!/bin/sh
# Makes the SD card image of a Gluur device.
#
#   build-image.sh INPUTS DEVICE [FOLDER]     writes gluur-DEVICE-VERSION.img in FOLDER (default: out)
#   build-image.sh --list                     all devices
#   build-image.sh --inputs DEVICE            what INPUTS holds for a device
#
# --test before INPUTS takes stand-ins for some files, and marks the image as one that does not start.
# --unlocked before INPUTS takes other files than those in images/DEVICE/parts.lock, and marks the image as no release.
# Needs Python 3.9, and e2fsprogs for images with ext4. No root rights; nothing is mounted.
set -eu
exec python3 -I "$(dirname "$0")/lib/build.py" "$@"
