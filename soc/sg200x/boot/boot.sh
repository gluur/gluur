# shellcheck shell=bash disable=SC2034
# SPDX-License-Identifier: BSD-3-Clause
# fip.bin for the NanoKVM boards: first stage, OpenSBI and U-Boot. See README.md.
#   VARIANT=vendor     without the patches in no-fuses, to compare. It can write fuses: do not
#                      start it.
#   VARIANT=mainline   U-Boot and OpenSBI of their own projects behind our first stage. It
#                      does not start boot.sd by itself.
BOOT_LICENSE=firmware/sg2002/LICENSE.fip.bin
BOOT_CROSS=$tools/tc/riscv64-linux-musl-x86_64/bin/riscv64-unknown-linux-musl-
FUSE_NAMES='efuse_(program|prog|write|power_on)|do_efusew|lock_efuse'
# Programs for other processors, keys, tests and headers "All rights reserved". The build reads none of them; for efuse.h we have our own.
BOOT_LEFT_OUT='fsbl/plat/cv181x/prebuilt fsbl/plat/keys fsbl/test/cv181x
	fsbl/plat/cv181x/include/security/efuse.h fsbl/plat/cv181x/include/security/cryptodma.h
	opensbi/pm_default_cv180x.bin opensbi/pm_default_cv181x.bin
	u-boot/drivers/jpeg/jdi_osal.c u-boot/drivers/jpeg/jdi_osal.h'
# The registers of the fuses are at 0x03050000 to 0x030500ff. Values are read from the
# copy at 0x03050100 and up. So many places form the address of this page, all to read:
FUSE_PAGE='lui[[:space:]]+[a-z0-9]+,0x3050$'
FUSE_PAGE_USES="bl2:1 fw_dynamic:0 u-boot:0"

boot_tools() {
	local f=$tools/tc
	mkdir -p "$f"
	# Only the C compiler and binutils for rv64 are needed.
	tar xzf "$DL"/riscv64-linux-musl-gcc-thead_*.tar.gz -C "$f" --wildcards \
		--exclude='*/cc1plus' --exclude='*lto-dump*' --exclude='*/lto1' \
		--exclude='*gdb*' --exclude='*-g++*' --exclude='*-c++' --exclude='*/plugin' \
		--exclude='*/share' --exclude='*libstdc++*' --exclude='*libsupc++*' \
		--exclude='*/rv32*' --exclude='*/lib32*' --exclude='*/include/c++' --exclude='*qemu*'
}

boot_build() {
	local t=$B/top rev f u b
	# The date of the commit of scpcom's LicheeSG-Nano-Build that names these sources.
	export SOURCE_DATE_EPOCH=1796410910
	u=$t/u-boot-2021.10
	for f in fsbl opensbi; do boot_source "$f" "$t/$f"; done
	boot_source u-boot "$u"

	rev=$(boot_rev fsbl)
	rev=${rev:0:7}
	apply "$t" "$here/boot/patches"
	if [ "${VARIANT:-}" != vendor ]; then
		apply "$t" "$here/boot/patches/no-fuses"
		cp "$here/boot/board/efuse.h" "$t/fsbl/plat/cv181x/include/security/"
		rev=$rev-gluur
	fi
	# No clock, and no name of a Git tree around it.
	sed -i "s|\$(shell date -Is)|$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%dT%H:%M:%SZ)|" \
		"$t/fsbl/make_helpers/build_macros.mk"
	sed -i "s|^BUILD_STRING := g\$(shell git.*|BUILD_STRING := g$rev|; /^BUILD_STRING := \${BUILD_STRING}/d" \
		"$t/fsbl/Makefile"

	# Our files for the board. The sources ask for them by these names.
	b=$here/boot/board
	mkdir -p "$t/fsbl/build" "$t/out"
	rm -f "$u/include/cvi_board_memmap.h" "$u/include/cvitek/cvitek.h"
	cp "$b/cvi_board_memmap.h" "$t/fsbl/build/"
	cp "$b/cvi_board_memmap.h" "$b/cvipart.h" "$u/include/"
	cp "$b/cvi_board_init.c" "$u/board/cvitek/"
	cp "$b/gluur.c" "$b"/screen.[ch] "$common"/boot-screen/*.[ch] "$u/board/cvitek/mars/"
	echo "obj-y += gluur.o screen.o screens.o picture.o" >> "$u/board/cvitek/mars/Makefile"
	cp "$b/sg2002_licheervnano_sd.dts" "$u/arch/riscv/dts/"
	cp "$b/u-boot.config" "$t/out/.config"
	cp "$b/opensbi.config" "$t/opensbi/platform/generic/configs/gluur_defconfig"

	vendor u-boot-config uboot_make olddefconfig
	kept "$b/u-boot.config" "$t/out/.config"
	vendor u-boot uboot_make u-boot.bin
	vendor opensbi make -C "$t/opensbi" -j"$J" CROSS_COMPILE="$BOOT_CROSS" PLATFORM=generic \
		PLATFORM_DEFCONFIG=gluur_defconfig FW_JUMP=n FW_PAYLOAD=n FW_FDT_PATH="$t/out/dts/dt.dtb"
	vendor fsbl fsbl_make
	[ "${VARIANT:-}" != mainline ] || boot_mainline "$t/fsbl/build/out/fip.bin"

	cp "$t/fsbl/build/out/fip.bin" "$B/pkg/"
	cp "$t/out/.config" "$B/pkg/u-boot.config"
	cp "$t/out/u-boot" "$B/elf/u-boot.elf"
	cp "$t/fsbl/build/out/bl2/bl2.elf" "$t/opensbi/build/platform/generic/firmware/fw_dynamic.elf" "$B/elf/"
}

# SD_BOOT: the commands for a card. PHY_CVITEK: the start of the network chip, in board.c.
# It has to run without the network of U-Boot too: the driver of Linux sets up the rest.
# CHIP and CVIBOARD make the name of the device tree, and of the configuration in boot.sd.
uboot_make() {
	make -C "$B/top/u-boot-2021.10" O="$B/top/out" -j"$J" ARCH=riscv CROSS_COMPILE="$BOOT_CROSS" \
		CHIP=sg2002 CVIBOARD="${BOARD#sg2002_}" CONFIG_USE_DEFAULT_ENV=y \
		KCFLAGS='-DCONFIG_SD_BOOT -DCONFIG_PHY_CVITEK' \
		HOSTCFLAGS="$hostinc" HOSTLDFLAGS="$hostlib" "$@"
}

# DDR3 memory with 1866 MT/s, the one in the package of the SG2002. Its makefile changes
# some of these values, so they may not stand behind "make".
fsbl_make() {
	CHIP_ARCH=CV181X ARCH=riscv BOOT_CPU=riscv DDR_CFG=ddr3_1866_x16 TPU_PERF_MODE=y STORAGE=sd \
		make -C "$B/top/fsbl" -j"$J" O="$B/top/fsbl/build/out" CROSS_COMPILE="$BOOT_CROSS" \
		LOADER_2ND_PATH="$B/top/out/u-boot.bin"
}

# Put mainline's U-Boot and OpenSBI in the place of ours in fip.bin.
boot_mainline() {
	local m=$B/top/mainline
	boot_source mainline-u-boot "$m/u-boot"
	boot_source mainline-opensbi "$m/opensbi"
	mainline_make() {
		make -C "$m/$1" -j"$J" CROSS_COMPILE="$BOOT_CROSS" HOSTCFLAGS="$hostinc" HOSTLDFLAGS="$hostlib" "${@:2}"
	}
	vendor mainline-config mainline_make u-boot sipeed_licheerv_nano_defconfig
	(cd "$m/u-boot" && scripts/config -d TOOLS_MKEFICAPSULE)
	vendor mainline-u-boot mainline_make u-boot u-boot.bin
	# The compiler knows another version of the vector instructions than OpenSBI.
	vendor mainline-opensbi mainline_make opensbi CC_SUPPORT_VECTOR=n PLATFORM=generic \
		FW_FDT_PATH="$m/u-boot/dts/dt.dtb"
	cp "$m/u-boot/.config" "$m/u-boot/u-boot" "$B/top/out/"
	cp "$m/opensbi/build/platform/generic/firmware/fw_dynamic.elf" "$B/top/opensbi/build/platform/generic/firmware/"
	python3 -B "$here/scripts/fip_replace.py" "$B/top/fsbl/plat/cv181x/fiptool.py" "$1" \
		"$m/opensbi/build/platform/generic/firmware/fw_dynamic.bin" "$m/u-boot/u-boot.bin"
}
