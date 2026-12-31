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
# The image loads the drivers in extra/ one by one, with "insmod". So each may need only others of them, and the two that the
# image loads before the Wi-Fi drivers. "extra/a.ko: extra/b.ko kernel/c.ko" is the form of modules.dep.
bad=$(awk -F: '$1 ~ /^extra\// { n = split($2, need, " "); for (i = 1; i <= n; i++)
	if (need[i] !~ /^extra\// && !($1 ~ /extra\/(aic8800_fdrv|8733bs)\.ko/ && need[i] ~ /\/(cfg80211|bluetooth|ecdh_generic|ecc|kpp)\.ko/)) print $1 " needs " need[i] }' \
	lib/modules/"$r"/modules.dep)
[ -z "$bad" ] || { echo "$bad"; exit 1; }
for b in $BOARDS; do [ -s "$b.dtb" ] || { echo "missing: $b.dtb"; exit 1; }; done
echo "$r, $(wc -l < SHA256SUMS) files"
