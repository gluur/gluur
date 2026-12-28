#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Every option in kernel/config has the value that is written there.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
bad=0 n=0
while read -r l; do
	n=$((n + 1))
	case $l in
	'# CONFIG'*) # an option can also be gone altogether
		! grep -q "^${l:2:-11}=" "$W/out/.config" ;;
	*) grep -qxF -- "$l" "$W/out/.config" ;;
	esac || { echo "lost: $l"; bad=1; }
done < <(grep -hE '^(CONFIG|# CONFIG)' "$here/kernel/config" ${VARIANT:+"$here/kernel/$VARIANT.config"})
[ $bad = 0 ] && echo "$n options"
