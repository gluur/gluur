#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# What README.md promises to an image is there.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
cd "$W/pkg"
sha256sum --quiet -c SHA256SUMS
r=$(release)
[ "$(ls lib/modules)" = "$r" ] || { echo "not one version in lib/modules"; exit 1; }
for f in boot.sd coda980.bin config System.map Image licenses/GPL-2.0 licenses/BSD-3-Clause \
	lib/modules/"$r"/{modules.dep,modules.alias,extra/nk_srtp.ko}; do
	[ -s "$f" ] || { echo "missing: $f"; exit 1; }
	[ "${f#lib/}" != "$f" ] || grep -qF "  ./$f" SHA256SUMS || { echo "no checksum: $f"; exit 1; }
done
for b in $BOARDS; do [ -s "$b.dtb" ] || { echo "missing: $b.dtb"; exit 1; }; done
echo "$r, $(wc -l < SHA256SUMS) files"
