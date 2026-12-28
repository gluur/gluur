#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# A second build of the boot loader in another directory gives the same files.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
[ -d "$here/boot" ] || { echo "no boot loader for $chip here"; exit 0; }
fresh boot-second
[ -z "${VARIANT:-}" ] || { echo "not for a VARIANT" >&2; exit 2; }
WORK=$W/boot-second DOWNLOADS=$DL "$soc/build.sh" "$chip" boot > "$W/boot-second.log" 2>&1 || {
	tail -20 "$W/boot-second.log"; exit 1; }
diff "$W/boot/pkg/SHA256SUMS" "$W/boot-second/boot/pkg/SHA256SUMS"
echo "$(wc -l < "$W/boot/pkg/SHA256SUMS") files are the same"
