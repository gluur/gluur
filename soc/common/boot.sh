# shellcheck shell=bash
# SPDX-License-Identifier: BSD-3-Clause
# The boot loader of a chip. Sourced after lib.sh, by the stage "boot" of build.sh and
# by the tests boot-*. CHIP/boot/boot.sh has what only this chip needs:
#   boot_tools    complete $tools, where the Debian packages are unpacked
#   boot_build    build in $B/top, and copy the results to $B/pkg and $B/elf
#   BOOT_LEFT_OUT files of the sources that the build does not read and that we do not
#                 pass on: programs and keys of the makers
#   BOOT_LICENSE  the licences of all parts together, for the archive with the source. Can
#                 be left out if each source has its own
#   BOOT_CROSS    prefix of the compiler and its tools
#   FUSE_NAMES    functions that write fuses, as a regular expression
#   FUSE_PAGE     code that forms the address of the fuses, and FUSE_PAGE_USES, how often
#                 each program has it, as PROGRAM:NUMBER. Both can be left out.
[ -d "$here/boot" ] || { echo "no boot loader for $chip here"; exit 0; }

B=$W/boot${VARIANT:+-$VARIANT}
src=$W/boot-src tools=$W/boot-tools
mkdir -p "$B" "$src"

# The boot loaders are older than Linux and need GCC. Nothing of what lib.sh sets for
# Linux and Clang may reach them.
unset LLVM LLVM_IAS LOCALVERSION ARCH CROSS_COMPILE KBUILD_BUILD_VERSION KBUILD_BUILD_TIMESTAMP
export PATH=$tools/usr/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export LD_LIBRARY_PATH=$tools/usr/lib/x86_64-linux-gnu
export BISON_PKGDATADIR=$tools/usr/share/bison M4=$tools/usr/bin/m4
hostinc="-I$tools/usr/include -I$tools/usr/include/x86_64-linux-gnu"
hostlib="-L$tools/usr/lib/x86_64-linux-gnu"

# The Debian packages of the kernel build, and what the chip adds.
boot_files() {
	files "$common/tools.lock" | grep '\.deb '
	files "$here/boot/downloads.lock"
}

# The mark says which list was unpacked, so a new one is not missed.
boot_unpack() {
	local f mark
	mark=$(boot_files | cat - "$here/boot/boot.sh" | sha256sum)
	[ "$(cat "$tools/mark" 2>/dev/null)" != "$mark" ] || return 0
	fresh "${tools##*/}"
	while read -r f _; do
		case $f in *.deb) dpkg-deb -x "$DL/$f" "$tools" ;; esac
	done < <(boot_files)
	! declare -F boot_tools >/dev/null || boot_tools
	echo "$mark" > "$tools/mark"
}

# boot_source NAME DIR: the commit in boot/sources.conf, or only the paths that stand
# after it, to DIR. Git compares the files with the commit.
boot_source() {
	local url rev parts g=$src/$1
	read -r url rev parts < <(awk -v n="$1" '$1 == n {$1 = ""; print}' "$here/boot/sources.conf")
	[ -n "$rev" ] || { echo "no source $1" >&2; exit 2; }
	# In the archive of boot_sources they are beside soc/.
	[ ! -d "$top/sources/$1" ] || { mkdir -p "$2"; cp -a "$top/sources/$1/." "$2/"; return; }
	read -ra parts <<< "$parts"
	if [ "$(git -C "$g" rev-parse -q --verify HEAD 2>/dev/null)" != "$rev" ]; then
		echo "fetch $1"
		rm -rf -- "${g:?}"
		git init -q "$g"
		git -C "$g" remote add origin "$url"
		git -C "$g" config remote.origin.promisor true
		git -C "$g" config remote.origin.partialclonefilter blob:none
		[ ${#parts[@]} = 0 ] || git -C "$g" sparse-checkout set --no-cone "${parts[@]}"
		git -C "$g" fetch -q --depth 1 --filter=blob:none origin "$rev"
		git -C "$g" checkout -q --detach "$rev"
	fi
	[ -z "$(git -C "$g" status --porcelain)" ] || { echo "$g was changed" >&2; exit 1; }
	mkdir -p "$2"
	tar cf - -C "$g" --exclude=.git . | tar xf - -C "$2"
}

boot_rev() { awk -v n="$1" '$1 == n {print $3}' "$here/boot/sources.conf"; }

# boot_sources FILE: everything that the boot loader is made from, for those who get it: the
# sources as they are, our patches and files, and the scripts. The compiler and the tools
# are named with their sums.
boot_sources() {
	local n f t=$B/source d
	d=$t/$(basename "$1" .tar.gz)
	rm -rf -- "${t:?}"
	mkdir -p "$d/soc/$chip" "$d/sources"
	cp "$top/LICENSE" "$d/"
	[ -z "${BOOT_LICENSE:-}" ] || cp "$top/$BOOT_LICENSE" "$d/"
	cp "$soc/build.sh" "$soc/test.sh" "$soc/LICENSE.GPL-2.0" "$d/soc/"
	cp -r "$common" "$d/soc/"
	cp -r "$here/boot" "$here/scripts" "$here/tests" "$here/soc.sh" "$here/sources.conf" "$d/soc/$chip/"
	while read -r n _; do
		case $n in '#'* | mainline-* | '') continue ;; esac
		boot_source "$n" "$d/sources/$n"
	done < "$here/boot/sources.conf"
	for f in $BOOT_LEFT_OUT; do
		[ -e "$d/sources/$f" ] || { echo "not there: $f" >&2; exit 1; }
		rm -r -- "$d/sources/$f"
	done
	cp "$here/boot/SOURCE.txt" "$d/README.txt"
	tar --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner --mode=u+w,go=rX -C "$t" -cf - "${d##*/}" | gzip -9n > "$1"
	rm -rf -- "${t:?}"
	ls -l "$1"
}

# Run a build of others. Its warnings stay in the log, and are counted: they do not
# stop it.
vendor() {
	local log=$B/$1.log
	shift
	"$@" > "$log" 2>&1 || { grep -nE 'rror|\*\*\*|undefined' "$log" | head -20; exit 1; }
	echo "$(grep -cE 'warning: ' "$log" || true) warnings in ${log#"$W"/}"
}

# QEMU for the tests, to $W/boot-qemu.
boot_qemu() {
	local f q=$W/boot-qemu
	download < <(files "$common/qemu.lock")
	[ -e "$q/ok" ] || {
		fresh boot-qemu
		for f in $(files "$common/qemu.lock" | cut -d' ' -f1); do dpkg-deb -x "$DL/$f" "$q"; done
		touch "$q/ok"
	}
}

# kept OPTIONS CONFIG: every option of ours is still in the configuration.
kept() {
	local l bad=0
	while read -r l; do
		case $l in
		'# CONFIG'*) ! grep -q "^${l:2:-11}=" "$2" ;;
		*) grep -qxF -- "$l" "$2" ;;
		esac || { echo "lost: $l" >&2; bad=1; }
	done < <(grep -E '^(CONFIG|# CONFIG)' "$1")
	[ $bad = 0 ] || exit 1
}

boot_all() {
	download < <(boot_files)
	boot_unpack
	rm -rf -- "${B:?}/top" "${B:?}/pkg" "${B:?}/elf"
	mkdir -p "$B/top" "$B/pkg" "$B/elf"
	boot_build
	(cd "$B/pkg" && sha256sum -- * > "$B/SHA256SUMS" && mv "$B/SHA256SUMS" .)
	rm -rf -- "${B:?}/top"
	ls -l "$B/pkg"
}

# shellcheck source=/dev/null
. "$here/boot/boot.sh"
