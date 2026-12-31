#!/bin/bash
# inputs.sh ALPINE GLUUR [LICENCES]: collects the inputs for this image, after `soc/build.sh rv1106 all boot`.
# ALPINE: gluur-alpine-VERSION-armv7.tar.gz, GLUUR: the server for ARM, linked statically.
# LICENCES: a folder with server.txt and COPYRIGHT-library.html.gz, from tools/licences.py of the `server` repository.
# WORK: the build folder of soc/build.sh. Default: out/rv1106
# Result in $WORK/inputs. Then: ./build-image.sh $WORK/inputs luckfox-picokvm
set -euo pipefail
J=${WORK:-$(dirname "$0")/../../out/rv1106}; O=$J/boot/pkg; K=${KERNEL:-$J/pkg}; I=$J/inputs
rm -rf "$I"; mkdir -p "$I/server"; cp -r "$K/lib/modules" "$I/"
cp "$1" "$I/"; cp "$2" "$I/server/gluur"; cp "$O/spl.bin" "$O/u-boot.itb" "$K/boot.fit" "$K/gluur,st7789v.bin" "$I/"
[ -z "${3:-}" ] || cp -r "$3" "$I/licences"
mkdir -p "$I/licences"
T=$(cd "$(dirname "$0")/../.." && pwd)
{
	cat "$T/images/luckfox-picokvm/kernel-licences.txt"
	printf '\n===== GNU General Public License, version 2 =====\n\n'; cat "$T/soc/LICENSE.GPL-2.0"
	printf '\n===== BSD 3-Clause, for our own parts =====\n\n'; cat "$T/LICENSE"
} > "$I/licences/kernel-and-firmware.txt"
du -sh "$I"
