#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Build Linux with the drivers and device trees for the boards with one chip.
#
# Usage: soc/build.sh CHIP all | STAGE...
#   CHIP    a directory here, such as sg200x
#   STAGE   download tools linux config kernel, the stages of the chip, drivers
#           package; "all" does them in this order
#           boot: the boot loader, on its own. It needs nothing of the kernel
#           boot-source: an archive with the complete source of the boot loader
# Environment:
#   WORK       build directory, about 4 GB (default: out/CHIP)
#   DOWNLOADS  directory of the downloaded files (default: WORK/downloads)
#   JOBS       parallel jobs (default: all processors)
#   VARIANT    NAME: add the options in CHIP/kernel/NAME.config, for a test
#   HEAVY      command in front of the heavy steps, such as nice
#   COMPILER_CACHE  program in front of the compiler, such as sccache (default: none)
#
# The result is in WORK/pkg. Runs on x86-64 Linux and installs nothing.
[ $# -gt 1 ] || { sed -n '3,19p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
chip=$1
shift
# shellcheck source=common/lib.sh
. "$(dirname "$0")/common/lib.sh"

# A chip that Linux does not support yet has the kernel of its maker, as "linux" in
# sources.conf.
own_linux() { grep -qs '^linux ' "$here/sources.conf"; }

stage_download() {
	download < <(own_linux || echo "linux-$VERSION.tar.xz $LINUX_SUM $LINUX_URL"
		files "$common/tools.lock" "$here/downloads.lock")
}

stage_tools() {
	local f
	[ -x "$tcbin/clang" ] || {
		fresh tc; tar xf "$DL/llvm-18.1.8-x86_64.tar.xz" -C "$W/tc"; }
	fresh tools
	while read -r f _; do
		case $f in *.deb) dpkg-deb -x "$DL/$f" "$W/tools" ;; esac
	done < <(files "$common/tools.lock")
	ln -sf "$(command -v kmod)" "$W/tools/usr/bin/depmod"
	ln -sf "$(command -v kmod)" "$W/tools/usr/bin/modinfo"
}

# Linux itself, then the patches for all chips, then what the chip takes from
# others (chip_linux), then our patches for this chip, then our own files.
stage_linux() {
	if own_linux; then
		fetch linux
	else
		fresh linux
		tar xf "$DL/linux-$VERSION.tar.xz" -C "$W/linux" --strip-components=1
		apply "$W/linux" "$common/linux/patches/backport"
		apply "$W/linux" "$common/linux/patches/pending"
	fi
	! declare -F chip_linux >/dev/null || chip_linux
	apply "$W/linux" "$here/kernel/patches"
	[ -z "${VARIANT:-}" ] || apply "$W/linux" "$here/kernel/$VARIANT.patches"
	[ ! -d "$here/kernel/files" ] || cp -r "$here/kernel/files/." "$W/linux/"
	cp "$here"/kernel/dts/* "$W/linux/$DTS/"
}

stage_config() {
	fresh out
	cat "$here/kernel/defconfig" ${VARIANT:+"$here/kernel/$VARIANT.config"} > "$W/out/.config"
	kmake -s olddefconfig
	"$common/tests/config.sh" "$chip"
}

stage_kernel() {
	local b t=()
	for b in $BOARDS; do t+=("$DTB_PREFIX/$b.dtb"); done
	strict kernel kmake "$IMAGE" modules "${t[@]}"
}

# Our own drivers that are not part of the kernel tree: modules/NAME.
stage_drivers() {
	local d n
	mkdir -p "$W/ko"
	for d in "$here"/modules/*/Makefile; do
		[ -e "$d" ] || continue
		d=${d%/*}
		n=${d##*/}
		fresh "$n"
		cp "$d"/* "$W/$n/"
		strict "$n" kmake KCFLAGS="-Werror -ffile-prefix-map=$W/=" M="$W/$n" modules
		cp "$W/$n"/*.ko "$W/ko/"
	done
}

# $W/pkg: kernel, device trees, System.map, config and lib/modules, without debug
# information, and what the chip adds.
stage_package() {
	local o=$W/pkg r b m
	r=$(release)
	fresh pkg
	cp "$W/out/arch/$ARCH/boot/$IMAGE" "$W/out/System.map" "$o/"
	cp "$W/out/.config" "$o/config"
	for b in $BOARDS; do cp "$W/out/$DTS/$b.dtb" "$o/"; done
	! declare -F chip_package >/dev/null || chip_package "$o"
	kmake -s INSTALL_MOD_PATH="$o" INSTALL_MOD_STRIP=1 modules_install
	rm -f -- "$o/lib/modules/${r:?}/build" "$o/lib/modules/${r:?}/source"
	mkdir -p "$o/lib/modules/$r/extra"
	for m in "$W"/ko/*.ko; do
		[ -e "$m" ] || continue
		llvm-strip --strip-debug -o "$o/lib/modules/$r/extra/${m##*/}" "$m"
	done
	depmod -b "$o" -F "$o/System.map" "$r"
	(cd "$o" && find . -type f -print0 | LC_ALL=C sort -z |
		xargs -0 sha256sum) > "$W/SHA256SUMS"
	mv "$W/SHA256SUMS" "$o/"
	du -sh "$o" "$o/lib"
}

# The boot loader has another compiler and its own sources: see common/boot.sh.
stage_boot() (
	# shellcheck source=common/boot.sh
	. "$common/boot.sh"
	boot_all
)

stage_boot-source() (
	# shellcheck source=common/boot.sh
	. "$common/boot.sh"
	mkdir -p "$B/pkg"
	boot_sources "$B/gluur-boot-$chip-source.tar.gz"
)

# shellcheck disable=SC2086
[ "$1" != all ] || set -- download tools linux config kernel $CHIP_STAGES drivers package
for s; do
	declare -F "stage_$s" >/dev/null || { echo "unknown stage $s" >&2; exit 2; }
	echo "== $s"
	"stage_$s"
done
