#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The archive with the source of the boot loader gives the same files, and has none of
# the files that we do not pass on.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
[ -d "$here/boot" ] || { echo "no boot loader for $chip here"; exit 0; }
[ -z "${VARIANT:-}" ] || { echo "not for a VARIANT" >&2; exit 2; }
"$soc/build.sh" "$chip" boot-source > "$W/boot-source.log" 2>&1 || { tail -20 "$W/boot-source.log"; exit 1; }
a=$W/boot/gluur-boot-$chip-source.tar.gz
cp "$a" "$a.first"
"$soc/build.sh" "$chip" boot-source > "$W/boot-source.log" 2>&1
cmp "$a.first" "$a"
rm "$a.first"
fresh boot-from-source
tar xzf "$a" -C "$W/boot-from-source" --strip-components=1
d=$W/boot-from-source
if find "$d" -name '*.pem' -o -name 'bl3[12].bin' -o -name '*bl1.bin' -o -name 'blcp*' -o -name 'ddr_param.bin' -o -name .git | grep .; then
	echo "these files may not be there"; exit 1
fi
# With the downloads there is no other way to the sources than the archive.
WORK=$d/out DOWNLOADS=$DL "$d/soc/build.sh" "$chip" boot > "$W/boot-source.log" 2>&1 || { tail -20 "$W/boot-source.log"; exit 1; }
[ -z "$(ls -A "$d/out/boot-src")" ] || { echo "a source was fetched"; exit 1; }
diff "$W/boot/pkg/SHA256SUMS" "$d/out/boot/pkg/SHA256SUMS"
rm -rf -- "${d:?}"
echo "$(stat -c %s "$a") bytes of source give the same boot loader"
