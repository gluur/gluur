# shellcheck shell=bash disable=SC2034
# SPDX-License-Identifier: BSD-3-Clause
# SG2002: NanoKVM Cube, Lite and PCIe.
ARCH=riscv
IMAGE=Image
CROSS_COMPILE=riscv64-linux-gnu-
DTS=arch/riscv/boot/dts/sophgo
DTB_PREFIX=sophgo
BOARDS="gluur-nanokvm gluur-nanokvm-cube gluur-nanokvm-lite gluur-nanokvm-pcie"
CHIP_STAGES="bootsd osdrv wifi firmware"
VM_CFLAGS="-march=rv64imafdc_zicsr_zifencei -mabi=lp64d"
# Other modules that the test starts, with what they need: the bus of the display.
VM_MODULES="i2c-gpio"
# Where the registers of the chip are in the virtual machine, see tests/vm/vm.dts.
VM_REGISTERS=0x90000000 VM_REGISTERS_SIZE=0x10000000
# The name that U-Boot on the cards asks for in boot.sd.
BOARD=sg2002_licheervnano_sd
# The video drivers of Sophgo that the server uses, in the order of their needs.
OSDRV="sys base cif vi vpss vcodec jpeg cvi_vc_drv"

# loader DIR IMAGE OUT: the kernel IMAGE packed with LZ4, behind the program that unpacks it.
loader() {
	clang --target=riscv64-linux-gnu -march=rv64imafdc -mabi=lp64d -mcmodel=medany -mno-strict-align \
		-O2 -Wall -Wextra -Werror -ffreestanding -fno-builtin -fno-stack-protector \
		-fno-asynchronous-unwind-tables -ffile-prefix-map="$here/=" -fno-pic -nostdlib -static -fuse-ld=lld \
		-Wl,-T,"$here/loader/loader.lds",--build-id=none,--orphan-handling=error \
		-o "$1/loader.elf" "$here/loader/loader.S" "$here/loader/unpack.c"
	llvm-objcopy -O binary "$1/loader.elf" "$1/loader.bin"
	lz4 -l -9 -q -c "$2" > "$1/Image.lz4"
	python3 -B "$here/scripts/pack_kernel.py" "$1/loader.bin" "$2" "$1/Image.lz4" "$3"
}

# boot.sd, a FIT image like the one on the cards.
stage_bootsd() {
	local b=$W/bootsd
	fresh bootsd
	cp "$W/out/arch/riscv/boot/Image" "$b/"
	loader "$b" "$b/Image" "$b/kernel"
	cp "$W/out/$DTS/gluur-nanokvm.dtb" "$b/board.dtb"
	"$W/out/usr/gen_init_cpio" -t "$SOURCE_DATE_EPOCH" \
		"$here/kernel/initramfs.txt" | gzip -9 -n > "$b/boot.cpio.gz"
	sed "s/@BOARD@/$BOARD/g" "$here/kernel/boot.its.in" > "$b/boot.its"
	(cd "$b" && mkimage -f boot.its boot.sd > "$W/bootsd.log")
}

stage_osdrv() {
	local m d
	fetch osdrv interdrv extdrv/wireless/aic8800 extdrv/wireless/rtl8733bs
	apply "$W/osdrv" "$here/modules/patches"
	# Libraries and firmware without source, which the build does not use.
	rm "$W"/osdrv/interdrv/cvi_vc_drv/vcodec/vpuapi/coda9/980_roi_rc_lib/*.a
	: > "$W/osdrv/interdrv/cvi_vc_drv/vcodec/sample/helper/fw_h264.h"
	: > "$W/osdrv/interdrv/cvi_vc_drv/vcodec/sample/helper/fw_h265.h"
	fresh ko
	for m in $OSDRV; do
		d=$W/osdrv/interdrv/$m
		(cd "$d" && CHIP_ARCH=SG200X CVIARCH=CV181X CVIARCH_L=cv181x \
			CHIP_ARCH_L=sg200x SDK_VER=musl_riscv64 INTRERDRV_FLAGS= \
			PWD=$d strict "osdrv-$m" kmake \
			KCFLAGS="-Werror -ffile-prefix-map=$W/=" M="$d" modules)
		cp "$d"/*.ko "$W/ko/"
	done
}

# Some boards have Wi-Fi: an AIC8800 or an RTL8733BS.
stage_wifi() {
	local d=$W/osdrv/extdrv/wireless f="-Werror -ffile-prefix-map=$W/="
	strict aic8800 kmake KCFLAGS="$f" M="$d/aic8800" CONFIG_AIC8800_BTLPM_SUPPORT=n modules
	PWD=$d strict rtl8733bs kmake KCFLAGS="$f" CONFIG_RTL8733BS=m M="$d/rtl8733bs" modules
	cp "$d"/aic8800/aic8800_{bsp,fdrv}/*.ko "$d"/rtl8733bs/*.ko "$W/ko/"
}

# Our own firmware for the H.264 encoder.
stage_firmware() {
	fresh firmware
	[ -x "$W/go/bin/go" ] || tar xf "$DL"/go1.*.tar.gz -C "$W"
	(cd "$here/firmware/coda980" &&
		export GOTOOLCHAIN=local GOPROXY=off GOFLAGS=-buildvcs=false GOENV=off &&
		export GOCACHE="$W/gocache" GOPATH="$W/gopath" CGO_ENABLED=0 &&
		"$W/go/bin/go" build -trimpath -o "$W/firmware/bitas" ./cmd/bitas &&
		"$W/firmware/bitas" -o "$W/firmware/coda980.bin" fw/src/m3.s)
}

chip_package() {
	cp "$W/firmware/coda980.bin" "$1/"
	cp "$W/bootsd/boot.sd" "$1/"
	mkdir "$1/licenses"
	cp "$soc/LICENSE.GPL-2.0" "$1/licenses/GPL-2.0"
	cp "$here/firmware/coda980/LICENSE" "$1/licenses/BSD-3-Clause"
}
