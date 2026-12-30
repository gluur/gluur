# shellcheck shell=bash disable=SC2034
# SPDX-License-Identifier: BSD-3-Clause
# RV1106: JetKVM and Luckfox PicoKVM. See ../README.md for what these names mean.
ARCH=arm
IMAGE=zImage
CROSS_COMPILE=arm-linux-gnueabihf-
DTS=arch/arm/boot/dts/rockchip
DTB_PREFIX=rockchip
BOARDS="rv1106g3-jetkvm-v2 rv1106g3-jetkvm-v2-sdmmc rv1106g3-luckfox-picokvm rv1106g3-luckfox-picokvm-emmc"
CHIP_STAGES=bootfit
VM_CFLAGS="-march=armv7-a -mfpu=vfpv3-d16 -mfloat-abi=hard"
# The test starts these, with the modules that they need.
VM_MODULES="tc358743 rk628-csi hdmi-bridge-prober phy-rockchip-inno-csidphy dw-mipi-csi2rx rockchip-cif
	rockchip-vepu540c rockchip-rga rk3_crypto rocket at24 pwm_bl
	panel-mipi-dbi edt-ft5x06 hynitron-cst816x
	videobuf2-vmalloc"

# Support for the chip comes from NanoKVM-OS. Four of its patches are for a newer
# Linux; kernel/adapted has them for ours.
chip_linux() {
	local p n
	fetch nanokvm-os soc/rv1106/kernel
	for p in "$W"/nanokvm-os/soc/rv1106/kernel/*.patch; do
		n=${p##*/}
		[ ! -e "$here/kernel/adapted/$n" ] || cp "$here/kernel/adapted/$n" "$p"
	done
	apply "$W/linux" "$W/nanokvm-os/soc/rv1106/kernel"
}

# Kernel and device trees for a system with updates.
stage_bootfit() {
	local b
	fresh bootfit
	cp "$W/out/arch/$ARCH/boot/$IMAGE" "$W/bootfit/"
	sed "s/@RELEASE@/$(release)/" "$here/kernel/boot.its" > "$W/bootfit/boot.its"
	for b in $BOARDS; do cp "$W/out/$DTS/$b.dtb" "$W/bootfit/"; done
	(cd "$W/bootfit" && mkimage -f boot.its boot.fit > "$W/bootfit.log")
}

# The commands that start the display: they belong into /lib/firmware.
chip_package() {
	cmp "$W/bootfit/$IMAGE" "$W/out/arch/$ARCH/boot/$IMAGE" || { echo "boot.fit has an older kernel: run the stage bootfit" >&2; exit 1; }
	cp "$W/bootfit/boot.fit" "$1/"
	python3 -B "$here/firmware/make-st7789v.py" "$1/gluur,st7789v.bin"
}
