#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# The builder for the PicoKVM: a good image, and inputs that must not become one. Starts nothing.
#   tests/picokvm.sh INPUTS                (complete; copied, not changed)
#   tests/picokvm.sh --start IMAGE QEMU    also starts kernel and system in a virtual machine: QEMU is the program qemu-system-arm
# The second form says nothing about the boot loader or the board: the virtual machine starts the kernel itself and is another board.
set -euo pipefail
top=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/picokvm.XXXXXX"); trap 'rm -rf "${work:?}"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
parts() { python3 -I - "$@" <<'P'
import struct, sys
image, out = open(sys.argv[1], "rb").read(), sys.argv[2]
fat = image[16 << 20:]
assert image[510:512] == b"\x55\xaa" and image[450] == 0x0e and struct.unpack_from("<I", image, 454)[0] == 32768
assert image[32768:32772] == b"RKNS" and image[8 << 20:(8 << 20) + 4] == b"\xd0\x0d\xfe\xed"
reserved, size = struct.unpack_from("<H", fat, 14)[0], struct.unpack_from("<H", fat, 22)[0]
table = struct.unpack_from("<%dH" % (size * 256), fat, reserved * 512)
root = (reserved + 2 * size) * 512
for at in range(root, root + 16384, 32):
    entry = fat[at:at + 32]
    if entry[0] and entry[11] == 0x20:
        cluster, length = struct.unpack_from("<HI", entry, 26)
        data = b""
        while 2 <= cluster < 0xfff0:
            data += fat[root + 16384 + (cluster - 2) * 2048:][:2048]
            cluster = table[cluster]
        name = (entry[:8].strip() + b"." + entry[8:11].strip()).decode().lower().strip(".")
        open(out + "/" + name.replace("~", "-"), "wb").write(data[:length])
open(out + "/disk", "wb").write(fat)
P
}
if [ "${1:-}" = --start ]; then
    mkdir "$work/p" "$work/d"; parts "$2" "$work/p"; mv "$work/p/disk" "$work/d/test-disk"
    gunzip -c "$work/p/initrd.gz" | (cd "$work/d" && cpio -i --quiet init)
    # The kernel takes several archives one after another. This one adds the disk, and shows a report at the end.
    sed 's/^sleep 300; save 4$/mount -r $card \/card; cat \/card\/report-3.txt; echo "== end"; reboot -f/' "$work/d/init" >"$work/init2"
    grep -q '== end' "$work/init2" || fail "the init changed; correct this test"
    cat "$work/init2" >"$work/d/init"; chmod 755 "$work/d/init"
    (cat "$work/p/initrd.gz"; cd "$work/d" && printf 'init\ntest-disk\n' | cpio -o -H newc --quiet | gzip -1) >"$work/initrd"
    timeout "${LIMIT:-180}" "$3" -machine virt -cpu cortex-a7 -m 512 -smp 1 -nographic -no-reboot -nic none -kernel "$work/p/zimage" \
        -initrd "$work/initrd" -append "console=ttyAMA0 panic=-1" </dev/null 2>&1 | tr -d '\r' >"$work/log" || true
    for w in '== the card is /dev/loop0' '== report 3 written' 'web: listening on https' 'the first visitor of the page makes the administrator' '^== end'; do
        grep -q "$w" "$work/log" && echo "ok    $w" || { tail -30 "$work/log"; fail "not seen: $w"; }
    done
    exit
fi
inputs=$(cd "$1" && pwd)
build() { "$top/build-image.sh" "$work/in" picokvm "$work/out" >"$work/log" 2>&1; }
fresh() { rm -rf "${work:?}/in" "${work:?}/out"; cp -R "$inputs" "$work/in"; }
refused() { if build; then fail "accepted, should say: $1"; fi; grep -qF -- "$1" "$work/log" || fail "should say \"$1\": $(cat "$work/log")"; [ -z "$(ls "$work/out" 2>/dev/null)" ] || fail "left an image: $1"; echo "ok    refused: $1"; }
fresh; build || fail "$(cat "$work/log")"
image=$(ls "$work"/out/*.img); mkdir "$work/p"; parts "$image" "$work/p"
cmp "$work/p/zimage" "$inputs/zimage"; cmp "$work/p/board.dtb" "$inputs/board.dtb"
cmp -n "$(wc -c <"$inputs/u-boot.itb")" "$inputs/u-boot.itb" <(tail -c +$(((8 << 20) + 1)) "$image")
gunzip -t <"$work/p/initrd.gz" && gunzip -c "$work/p/initrd.gz" | cpio -it --quiet 2>/dev/null | grep -qx init || fail "no init"
echo "ok    the image has what went in"
first=$(cut -d' ' -f1 "$image.sha256"); fresh; build; [ "$first" = "$(cut -d' ' -f1 "$work"/out/*.sha256)" ] || fail "not the same image twice"
echo "ok    the same image twice"
for f in spl.bin u-boot.itb zimage board.dtb busybox server/gluur; do fresh; rm "$work/in/$f"; refused "missing in the inputs: $f"; done
fresh; head -c 170000 /dev/zero >"$work/in/spl.bin"; refused "the start loads at most"
fresh; cp "$work/in/zimage" "$work/in/server/gluur"; refused "server/gluur is not a program for 32-bit ARM"
fresh; cp "$work/in/spl.bin" "$work/in/zimage"; refused "zimage is not a kernel"
fresh; cp "$work/in/u-boot.itb" "$work/in/board.dtb"; refused "not the device tree of the PicoKVM"
fresh; rm "$work/in/private-image"; echo 1209:0001 >"$work/in/usb-id"; refused "may not be in a released image"
fresh; echo x >"$work/in/authorized_keys"; refused "authorized_keys is not supported"
fresh; mkdir "$work/in/modules/other"; echo x >"$work/in/modules/other/x"; refused "one kernel release"
echo "all as it should be"
