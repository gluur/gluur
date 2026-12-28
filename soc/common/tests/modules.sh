#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The modules fit the kernel, and no file names the machine that built it.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
o=$W/pkg bad=0
[ "$(find "$o" -name '*.ko' -exec modinfo -F vermagic {} \; | sort -u | wc -l)" = 1 ] || {
	echo "modules for different kernels"; bad=1; }
missing=$(depmod -n -e -b "$o" -F "$o/System.map" "$(release)" 2>&1 >/dev/null)
[ -z "$missing" ] || { echo "$missing"; bad=1; }
(cd "$o" && sha256sum -c --quiet SHA256SUMS) || bad=1
if grep -rlF "$W" "$o"; then echo "files name the build directory"; bad=1; fi
[ $bad = 0 ] && echo "$(release), $(find "$o" -name '*.ko' | wc -l) modules, $IMAGE $(stat -c %s "$o/$IMAGE") bytes"
