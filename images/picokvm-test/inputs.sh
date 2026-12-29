#!/bin/bash
# inputs.sh GLUUR BUSYBOX: collects the inputs for this image after `soc/build.sh rv1106 all boot`. For tests only.
# GLUUR: the server for ARM, BUSYBOX: BusyBox for ARM, both linked statically.
# WORK: the build folder of soc/build.sh. Default: out/rv1106
# Result in $WORK/inputs-picokvm. Then: ./build-image.sh $WORK/inputs-picokvm-test picokvm-test
set -euo pipefail
J=${WORK:-$(dirname "$0")/../../out/rv1106}; O=$J/boot/pkg; K=$J/pkg; I=$J/inputs-picokvm-test
mkdir -p "$I/server"; rm -rf "${I:?}/modules"; cp -r "$K/lib/modules" "$I/"
cp "$1" "$I/server/gluur"; cp "$2" "$I/busybox"; cp "$O/spl.bin" "$O/u-boot.itb" "$I/"
cp "$K/zImage" "$I/zimage"; cp "$K/rv1106g3-luckfox-picokvm.dtb" "$I/board.dtb"
cp "$K/gluur,st7789v.bin" "$I/"
# A number for private tests only, of pid.codes. An image with it is never released.
echo 1209:0001 >"$I/usb-id"; echo "test card" >"$I/private-image"
du -sh "$I"
