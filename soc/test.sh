#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Test what build.sh made.
#
# Usage: soc/test.sh CHIP [TEST...]
#   Without a TEST: all for the kernel in common/tests and CHIP/tests at the same time,
#   but not "reproducible", which builds everything a second time.
#   boot: all for the boot loader, which are the tests boot-*, but not
#   "boot-reproducible" and "boot-source".
# The environment is that of build.sh.
[ $# -gt 0 ] || { sed -n '3,10p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
chip=$1
shift
# shellcheck source=common/lib.sh
. "$(dirname "$0")/common/lib.sh"

mkdir -p "$W/tests"
want=${1:-kernel}
case $want in
boot)
	[ -d "$here/boot" ] || { echo "no boot loader for $chip here"; exit 0; }
	shift ;;
esac
[ $# -gt 0 ] || for t in "$common"/tests/*.sh "$here"/tests/*.sh; do
	t=${t##*/} t=${t%.sh} kind=kernel
	case $t in
	reproducible | boot-reproducible | boot-source) continue ;;
	boot-*) kind=boot ;;
	esac
	[ $kind != "$want" ] || set -- "$@" "$t"
done
pids=()
for t; do
	f=$here/tests/$t.sh
	[ -e "$f" ] || f=$common/tests/$t.sh
	[ -e "$f" ] || { echo "unknown test $t" >&2; exit 2; }
	"$f" "$chip" > "$W/tests/$t.log" 2>&1 &
	pids+=($!)
done
bad=0 i=0
for t; do
	if wait "${pids[i]}"; then
		echo "passed $t: $(tail -1 "$W/tests/$t.log")"
	else
		echo "FAILED $t:"; sed 's/^/    /' "$W/tests/$t.log" | tail -30
		bad=1
	fi
	i=$((i + 1))
done
exit $bad
