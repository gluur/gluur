# shellcheck shell=bash disable=SC2034
# SPDX-License-Identifier: BSD-3-Clause
# First stage (SPL) and U-Boot for the RV1106. See README.md.
BOOT_CROSS=arm-linux-gnueabihf-
BOOT_LEFT_OUT=''
FUSE_NAMES='secure_otp|otp_write|burn_key|efuse_(write|prog)'

# The name of the compiler without its version stands in U-Boot.
boot_tools() { ln -s "${BOOT_CROSS}gcc-14" "$tools/usr/bin/${BOOT_CROSS}gcc"; }

boot_build() {
	local t=$B/top u=$B/top/src/sysdrv/source/uboot/u-boot o=$B/top/out f=$here/boot/gluur.config
	export SOURCE_DATE_EPOCH=0
	unset KBUILD_BUILD_USER KBUILD_BUILD_HOST
	boot_source luckfox "$t/src"
	apply "$u" "$here/boot/patches"
	# Our command for the display, only for U-Boot itself. The first stage has no room for it.
	cp "$here"/boot/board/{gluur.c,usb.c,panel.[ch],which.[ch],pictures.bin,usb-pictures.bin} "$u/board/rockchip/evb_rv1106/"
	cp "$here/boot/board/gluur-screen.dtsi" "$u/arch/arm/dts/"
	cp "$here/boot/board/gluur-usb.dts" "$u/arch/arm/dts/rv1106-gluur-usb.dts"
	echo '#include "gluur-screen.dtsi"' >> "$u/arch/arm/dts/rv1106-evb.dts"
	cat >> "$u/board/rockchip/evb_rv1106/Makefile" <<-'M'
	ifndef CONFIG_SPL_BUILD
	obj-y += gluur.o panel.o which.o
	obj-$(CONFIG_SUPPORT_USBPLUG) += usb.o
	gluur-pictures := board/rockchip/evb_rv1106/$(if $(CONFIG_SUPPORT_USBPLUG),usb-)pictures.bin
	CFLAGS_gluur.o += -DGLUUR_PICTURES='"$(srctree)/$(gluur-pictures)"'
	$(obj)/gluur.o: $(srctree)/$(gluur-pictures)
	endif
	M
	mk() {
		make -C "$u" O="$o" -j"$J" ARCH=arm CROSS_COMPILE="$BOOT_CROSS" CC="${BOOT_CROSS}gcc -mfloat-abi=soft" \
			HOSTCFLAGS="$hostinc -O2 -fcommon" HOSTLDFLAGS="$hostlib" \
			KCFLAGS="-Wno-error -ffile-prefix-map=$u/=" "$@"
	}
	vendor defconfig mk luckfox_rv1106_uboot_defconfig
	cat "$f" >> "$o/.config"
	vendor config mk olddefconfig
	kept "$f" "$o/.config"
	vendor build mk all
	[ "$(stat -c %s "$o/spl/u-boot-spl.bin")" -le $((0x28000)) ] || {
		echo "the first stage is larger than 160 KiB" >&2; exit 1; }
	cp "$o/spl/u-boot-spl.bin" "$B/pkg/spl.bin"
	cp "$o/.config" "$B/pkg/u-boot.config"
	cp "$o/u-boot" "$B/elf/u-boot.elf"
	cp "$o/spl/u-boot-spl" "$B/elf/spl.elf"
	cp "$here/boot/u-boot.its" "$o/"
	(cd "$o" && PATH=$o/scripts/dtc:$PATH tools/mkimage -f u-boot.its -E "$B/pkg/u-boot.itb" > "$B/mkimage.log")

	# The helper for installing over USB: the same source with other options.
	o=$B/top/usb
	f=$here/boot/usb.config
	vendor usb-defconfig mk rockchip-usbplug_defconfig
	cat "$u/configs/rv1106-usbplug.config" "$f" >> "$o/.config"
	vendor usb-config mk olddefconfig
	kept "$f" "$o/.config"
	vendor usb-build mk all
	cp "$o/usbplug.bin" "$B/pkg/usb.bin"
	cp "$o/.config" "$B/pkg/usb.config"
	cp "$o/u-boot" "$B/elf/usb.elf"
}
