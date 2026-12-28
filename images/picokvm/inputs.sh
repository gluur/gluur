#!/bin/bash
# inputs.sh GLUUR BUSYBOX: collects the inputs for this image after `boot-rv1106` and `linux-rv1106` are built. For tests only.
# GLUUR: the server for ARM, BUSYBOX: BusyBox for ARM, both linked statically. WORK: the build folder of both repositories.
# Result in $WORK/inputs-picokvm. Then: ./build-image.sh inputs-picokvm picokvm
set -euo pipefail
J=${WORK:?set WORK to the build folder}; O=$J/uboot/result; K=$J/kernel/out; I=$J/inputs-picokvm
V=$(cat "$K/include/config/kernel.release"); M=$I/modules/$V
mkdir -p "$I/server"; rm -rf "${I:?}/modules"; mkdir -p "$M/kernel"
cp "$1" "$I/server/gluur"; cp "$2" "$I/busybox"; cp "$O/spl.bin" "$O/u-boot.itb" "$I/"
cp "$K/arch/arm/boot/zImage" "$I/zimage"; cp "$K/arch/arm/boot/dts/rockchip/rv1106g3-luckfox-picokvm.dtb" "$I/board.dtb"
cp "$K/gluur,st7789v.bin" "$I/"
(cd "$K" && find . -name '*.ko' ! -path './parts/*' | cpio -pdm --quiet "$M/kernel"); cp "$K"/modules.{order,builtin,builtin.modinfo} "$M/"
# A number for private tests only, of pid.codes. An image with it is never released.
echo 1209:0001 >"$I/usb-id"; echo "test card" >"$I/private-image"
du -sh "$I"
