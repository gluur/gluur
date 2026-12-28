#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# No part of the boot loader has code that writes fuses. A fuse cannot be written back:
# a wrong one makes a board useless.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
# shellcheck source=../boot.sh
. "$common/boot.sh"
bad=0 n=0
for f in "$B"/elf/*.elf; do
	e=${f##*/} e=${e%.elf} n=$((n + 1))
	"${BOOT_CROSS}nm" "$f" > "$B/$e.nm"
	[ "$(wc -l < "$B/$e.nm")" -gt 50 ] || { echo "$e: too few names to check"; bad=1; }
	if grep -iE "$FUSE_NAMES" "$B/$e.nm"; then echo "$e: writes fuses"; bad=1; fi
	# Code without a name: count where the address of the fuses is made.
	[ -n "${FUSE_PAGE:-}" ] || continue
	uses=$e:$("${BOOT_CROSS}objdump" -d "$f" | grep -cE "$FUSE_PAGE" || true)
	case " $FUSE_PAGE_USES " in
	*" $uses "*) ;;
	*) echo "$uses uses of the fuses, not as in $FUSE_PAGE_USES"; bad=1 ;;
	esac
done
[ $n -gt 0 ] || { echo "nothing to check"; bad=1; }
[ $bad = 0 ] && echo "$n programs, none writes fuses"
