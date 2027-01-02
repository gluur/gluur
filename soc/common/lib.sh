# shellcheck shell=bash
# SPDX-License-Identifier: BSD-3-Clause
# For build.sh, test.sh and the tests: directories, tools and a few functions.
# Sourced with chip= set to the name of a directory in soc/.
set -euo pipefail
umask 022
soc=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
top=$(cd "$soc/.." && pwd)
common=$soc/common
here=$soc/${chip:?}
[ -f "$here/soc.sh" ] || { echo "unknown chip: $chip" >&2; exit 2; }

W=${WORK:-$top/out/$chip}
mkdir -p "$W"; W=$(cd "$W" && pwd)
DL=${DOWNLOADS:-$W/downloads}
mkdir -p "$DL"; DL=$(cd "$DL" && pwd)
J=${JOBS:-$(nproc)}
heavy=${HEAVY:-}
cache=${COMPILER_CACHE:-}
read -r VERSION LINUX_SUM LINUX_URL < <(grep -v '^#' "$common/linux/version.lock")

# No path of this machine, no name of it and no clock in the results.
export KBUILD_BUILD_USER=gluur KBUILD_BUILD_HOST=build KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP="2026-12-25 00:00:00 +0000"
export SOURCE_DATE_EPOCH=1798156800 TZ=UTC LC_ALL=C
# Set but empty: otherwise setlocalversion adds "+" outside a tag.
export LOCALVERSION=
# Some drivers ask Git for a version. They must not find this repository around the
# build directory: the result would depend on where it is.
export GIT_CEILING_DIRECTORIES=$W
unset MAKEFLAGS KCFLAGS
# soc.sh sets CROSS_COMPILE. It only sets the Clang target: no program with this
# prefix is in the path, so a GNU tool is not used unnoticed.
export LLVM=1 LLVM_IAS=1
tcbin=$W/tc/llvm-18.1.8-x86_64/bin
export PATH=$tcbin:$W/tools/usr/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export LD_LIBRARY_PATH=$W/tools/usr/lib/x86_64-linux-gnu
export BISON_PKGDATADIR=$W/tools/usr/share/bison M4=$W/tools/usr/bin/m4
hostinc="-I$W/tools/usr/include -I$W/tools/usr/include/x86_64-linux-gnu"

kmake() {
	$heavy make -C "$W/linux" O="$W/out" -j"$J" HOSTCFLAGS="$hostinc" \
		HOSTLDFLAGS="-fuse-ld=lld -L$W/tools/usr/lib/x86_64-linux-gnu" \
		${cache:+CC="$cache clang" HOSTCC="$cache clang"} "$@"
}

# strict NAME COMMAND...: run it, and fail if it gives any warning. -Werror stops
# the compiler already, but the device trees, modpost and the linker only tell.
strict() {
	local log=$W/$1.log
	shift
	"$@" 2>&1 | tee "$log"
	if grep -iE 'warning[: (]' "$log"; then
		echo "warnings are not allowed" >&2; exit 1
	fi
}

# fresh NAME: an empty directory in the build directory.
fresh() {
	rm -rf -- "${W:?}/${1:?}"
	mkdir -p "$W/$1"
}

# apply DIR PATCHDIR: every patch must fit exactly.
apply() {
	local p
	for p in "$2"/*.patch; do
		[ -e "$p" ] || continue
		echo "patch ${p#"$top"/}"
		patch -d "$1" -p1 -s -F0 --no-backup-if-mismatch < "$p"
	done
}

# files LOCK...: the lines of these lists that name a file.
files() {
	local f
	for f; do [ ! -e "$f" ] || grep -v '^#' "$f"; done
}

# download < LINES. Every file is checked each time, also one from an earlier build.
download() {
	local f sum url
	while read -r f sum url; do
		if [ ! -e "$DL/$f" ]; then
			echo "download $f"
			curl -sfL --retry 3 --proto '=https' -o "$DL/$f.part" "$url"
			mv "$DL/$f.part" "$DL/$f"
		fi
		echo "$sum  $DL/$f" | sha256sum -c --quiet || {
			echo "wrong checksum: $f; delete it and try again" >&2; exit 1; }
	done
}

# fetch NAME [PATH...]: the commit in sources.conf, or only parts of it, to $W/NAME.
fetch() {
	local name=$1 url rev
	shift
	read -r url rev < <(awk -v n="$name" '$1 == n {print $2, $3}' "$here/sources.conf")
	if [ ! -d "$W/$name.git" ]; then
		git init -q --bare "$W/$name.git"
		git -C "$W/$name.git" remote add origin "$url"
	fi
	git -C "$W/$name.git" cat-file -e "$rev^{commit}" 2>/dev/null ||
		git -C "$W/$name.git" fetch -q --depth 1 origin "$rev"
	fresh "$name"
	git -C "$W/$name.git" archive "$rev" "$@" | tar xf - -C "$W/$name"
}

release() { cat "$W/out/include/config/kernel.release"; }

# vm_modules DIR OUT: our own drivers, and VM_MODULES with all that they need. They
# go to OUT/ko, and OUT/modules.h has the names of the latter in the right order.
vm_modules() {
	local m f all=()
	cp "$1"/extra/*.ko "$2/ko/" 2>/dev/null || true
	for m in ${VM_MODULES:-}; do
		f=$(grep -E "^[^:]*/$m\.ko:" "$1/modules.dep") || { echo "no module $m"; return 1; }
		# modules.dep has the last one to load first.
		for f in $(echo "${f/:/}" | tr ' ' '\n' | tac); do
			case " ${all[*]} " in *" $f "*) ;; *) all+=("$f") ;; esac
		done
	done
	for f in "${all[@]}"; do
		cp "$1/$f" "$2/ko/"
		f=${f##*/}
		echo "\"${f%.ko}\","
	done > "$2/modules.h"
}

# vm QEMU [ARG...]: start the built kernel in QEMU, with tests/vm/vm.dts, and with
# tests/vm/init.c and our drivers in its first file system. The test program ends
# with "test passed, 0 failed", and the kernel may not complain either.
#   VM_INIT, VM_DTS, VM_DIR   another test program, device tree, folder in WORK
#   VM_TWICE                  the kernel may crash and start again
vm() {
	local qemu=$1 o=${VM_DIR:-$W/vm} q=$W/qemu m nolibc=$W/linux reboot=(-no-reboot) lock
	[ -z "${VM_TWICE:-}" ] || reboot=()
	shift
	# Two tests at the same time prepare one after the other: they share the source.
	exec {lock}> "$W/vm.lock"
	flock "$lock"
	download < <(files "$common/qemu.lock")
	if [ ! -x "$q/usr/bin/$qemu" ]; then
		fresh qemu
		for m in $(files "$common/qemu.lock" | cut -d' ' -f1); do dpkg-deb -x "$DL/$m" "$q"; done
	fi
	# The small C library of the test program is a part of Linux. An older Linux
	# has less of it, so then it comes from ours.
	if grep -qs '^linux ' "$here/sources.conf"; then
		download <<< "linux-$VERSION.tar.xz $LINUX_SUM $LINUX_URL"
		nolibc=$W/nolibc
		fresh nolibc
		tar xf "$DL/linux-$VERSION.tar.xz" -C "$nolibc" --strip-components=1 \
			"linux-$VERSION/tools/include"
	fi
	fresh "${o##*/}"
	kmake -s INSTALL_HDR_PATH="$o/headers" headers_install
	clang -E -nostdinc -undef -D__DTS__ -x assembler-with-cpp \
		-I"$W/linux/$DTS" -I"$W/linux/scripts/dtc/include-prefixes" \
		"${VM_DTS:-$here/tests/vm/vm.dts}" -o "$o/vm.dts"
	"$W/out/scripts/dtc/dtc" -q -I dts -O dtb -o "$o/vm.dtb" "$o/vm.dts"
	mkdir "$o/ko"
	vm_modules "$W/pkg/lib/modules/$(release)" "$o"
	# shellcheck disable=SC2086
	clang --target="${CROSS_COMPILE%-}" $VM_CFLAGS -static -nostdlib -nostdinc \
		-isystem "$(clang -print-resource-dir)/include" -Os -Wall -Wextra -Werror \
		-fno-stack-protector -fno-builtin -I"$nolibc/tools/include/nolibc" -I"$o/headers/include" \
		-I"$common/tests" -fuse-ld=lld -I"$o" -o "$o/init" "${VM_INIT:-$here/tests/vm/init.c}"
	# Drivers that only the test has: tests/vm/NAME.
	for m in "$here"/tests/vm/*/Makefile; do
		[ -e "$m" ] || continue
		cp -r "${m%/*}" "$o/"
		m=${m%/*}
		kmake -s KCFLAGS=-Werror M="$o/${m##*/}" modules
		cp "$o/${m##*/}"/*.ko "$o/ko/"
	done
	if [ -n "${VM_REGISTERS:-}" ]; then
		cp -r "$common/tests/vm-registers" "$o/"
		kmake -s KCFLAGS="-Werror -DVM_REGISTERS=$VM_REGISTERS -DVM_REGISTERS_SIZE=$VM_REGISTERS_SIZE" \
			M="$o/vm-registers" modules
		for m in "$o"/ko/*.ko; do
			llvm-objcopy --redefine-sym ioremap_prot=vm_ioremap_prot "$m"
		done
		cp "$o/vm-registers/vm_registers.ko" "$o/ko/"
	fi
	{
		echo "dir /dev 755 0 0"
		echo "nod /dev/console 600 0 0 c 5 1"
		echo "dir /ko 755 0 0"
		echo "file /init $o/init 755 0 0"
		for m in "$o"/ko/*.ko; do
			[ -e "$m" ] || continue # a chip without drivers to load
			echo "file /ko/${m##*/} $m 644 0 0"
		done
	} > "$o/files"
	"$W/out/usr/gen_init_cpio" "$o/files" | gzip -1 > "$o/initrd"
	exec {lock}>&-
	LD_LIBRARY_PATH=$q/usr/lib/x86_64-linux-gnu:$W/tools/usr/lib/x86_64-linux-gnu timeout 100 "$q/usr/bin/$qemu" \
		-L "$q/usr/share/qemu" "$@" -nographic "${reboot[@]}" -nic none \
		-kernel "$W/pkg/$IMAGE" -dtb "$o/vm.dtb" -initrd "$o/initrd" \
		< /dev/null 2>&1 | if [ -n "${VM_SHOW:-}" ]; then tee "$o/log"; else cat > "$o/log"; fi || true
	tr -d '\r' < "$o/log" | sed 's/^\[ *[0-9.]*\] //' > "$o/text"
	grep -E '^(ok  |FAIL|test )' "$o/text" || tail -20 "$o/log"
	if [ -z "${VM_TWICE:-}" ] && grep -nE 'BUG:|WARNING:|Oops|Kernel panic - not|Call Trace|INFO: .*(hung|stall)' "$o/text"; then
		echo "the kernel complains, see $o/log"; return 1
	fi
	grep -qx 'test passed, 0 failed' "$o/text"
}

# shellcheck source=/dev/null
. "$here/soc.sh"
export ARCH CROSS_COMPILE
