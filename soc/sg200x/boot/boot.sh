# shellcheck shell=bash disable=SC2034
# SPDX-License-Identifier: BSD-3-Clause
# fip.bin for the NanoKVM boards: first stage, OpenSBI and U-Boot. See README.md.
#   VARIANT=vendor     without our patches, to compare. It can write fuses: do not start it.
#   VARIANT=mainline   U-Boot and OpenSBI of their own projects behind our first stage. It
#                      does not start boot.sd by itself, and was not on a board.
BOOT_CROSS=$tools/tc/riscv64-linux-musl-x86_64/bin/riscv64-unknown-linux-musl-
FUSE_NAMES='efuse_(program|prog|write|power_on)|do_efusew|lock_efuse'
# The registers of the fuses are at 0x03050000 to 0x030500ff. Values are read from the
# copy at 0x03050100 and up. So many places form the address of this page, all to read:
FUSE_PAGE='lui[[:space:]]+[a-z0-9]+,0x3050$'
FUSE_PAGE_USES="bl2:1 fw_dynamic:0 u-boot:3"
[ "${VARIANT:-}" != mainline ] || FUSE_PAGE_USES="bl2:1 fw_dynamic:0 u-boot:0"

boot_tools() {
	local t b f=$tools/tc
	mkdir -p "$f/riscv64-linux-x86_64/bin"
	# Only the C compiler and binutils for rv64 are needed.
	tar xzf "$DL"/riscv64-linux-musl-gcc-thead_*.tar.gz -C "$f" --wildcards \
		--exclude='*/cc1plus' --exclude='*lto-dump*' --exclude='*/lto1' \
		--exclude='*gdb*' --exclude='*-g++*' --exclude='*-c++' --exclude='*/plugin' \
		--exclude='*/share' --exclude='*libstdc++*' --exclude='*libsupc++*' \
		--exclude='*/rv32*' --exclude='*/lib32*' --exclude='*/include/c++' --exclude='*qemu*'
	# The first stage asks for the compiler with glibc. It links no C library, so the
	# same compiler for musl does the job.
	b=$f/riscv64-linux-x86_64/bin/riscv64-unknown-linux-gnu-
	for t in "$BOOT_CROSS"*; do
		printf '#!/bin/sh\nexec %s "$@"\n' "$t" > "$b${t##*-musl-}"
		chmod +x "$b${t##*-musl-}"
	done
}

boot_build() {
	local t=$B/top b=sg200x/$BOARD rev f
	# The date of the commit of scpcom's LicheeSG-Nano-Build that names these sources.
	export SOURCE_DATE_EPOCH=1796410910
	for f in build fsbl opensbi; do boot_source "$f" "$t/$f"; done
	boot_source u-boot "$t/u-boot-2021.10"
	mkdir -p "$t/host-tools" "$t/ramdisk"
	ln -s "$tools/tc" "$t/host-tools/gcc"

	rev=$(boot_rev fsbl)
	rev=${rev:0:7}
	if [ "${VARIANT:-}" != vendor ]; then
		apply "$t" "$here/boot/patches"
		rev=$rev-gluur
	fi
	# Nothing for the second core, like the original cards.
	sed -i 's/^CONFIG_ENABLE_FREERTOS=y/# CONFIG_ENABLE_FREERTOS is not set/' \
		"$t/build/boards/$b/${BOARD}_defconfig"
	# 75 MB of memory for video, like the original cards.
	sed -i 's/ION_SIZE = .* \* SIZE_1M$/ION_SIZE = 75 * SIZE_1M/' "$t/build/boards/$b/memmap.py"
	grep -q '    ION_SIZE = 75 \* SIZE_1M' "$t/build/boards/$b/memmap.py"
	# No clock, and no name of a Git tree around it.
	sed -i "s|\$(shell date -Is)|$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%dT%H:%M:%SZ)|" \
		"$t/fsbl/make_helpers/build_macros.mk"
	sed -i "s|^BUILD_STRING := g\$(shell git.*|BUILD_STRING := g$rev|; /^BUILD_STRING := \${BUILD_STRING}/d" \
		"$t/fsbl/Makefile"

	vendor build boot_vendor "$t"
	[ "${VARIANT:-}" != mainline ] || boot_mainline "$t/install/soc_$BOARD/fip.bin"
	cp "$t/install/soc_$BOARD/fip.bin" "$B/pkg/"
	cp "$t/u-boot-2021.10/build/$BOARD/.config" "$B/pkg/u-boot.config"
	cp "$t/build/.config" "$B/pkg/board.config"
	# Its guard has a sum of the path of the folder.
	sed 's/__BOARD_MMAP__[0-9a-f]*__/__BOARD_MMAP__/' "$t/build/output/$BOARD/cvi_board_memmap.h" \
		> "$B/pkg/cvi_board_memmap.h"
	find "$t/fsbl/build" -name bl2.elf -exec cp {} "$B/elf/" \;
	cp "$t/u-boot-2021.10/build/$BOARD/u-boot" "$B/elf/u-boot.elf"
	cp "$t/opensbi/build/platform/generic/firmware/fw_dynamic.elf" "$B/elf/"
}

# Sophgo's own build is made of shell functions that do not work with "set -eu".
boot_vendor() (
	cd "$1"
	set +eu
	# shellcheck source=/dev/null
	. build/cvisetup.sh
	defconfig "$BOARD" && build_uboot
)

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
	cp "$m/u-boot/.config" "$m/u-boot/u-boot" "$B/top/u-boot-2021.10/build/$BOARD/"
	cp "$m/opensbi/build/platform/generic/firmware/fw_dynamic.elf" "$B/top/opensbi/build/platform/generic/firmware/"
	python3 -B "$here/scripts/fip_replace.py" "$B/top/fsbl/plat/cv181x/fiptool.py" "$1" \
		"$m/opensbi/build/platform/generic/firmware/fw_dynamic.bin" "$m/u-boot/u-boot.bin"
}
