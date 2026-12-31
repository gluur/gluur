#!/bin/sh
# Looks inside a finished image, with other tools than those that made it where there are some. For the read-only system that is
# unsquashfs, if it is installed; without it, only the reader of this repository looks inside. Linux itself mounts it in the other tests.
#
#   images/nanokvm/tests/inspect.sh IMAGE
#
# Needs sfdisk, mtools, fsck.fat, python3. Nothing is mounted.
set -eu
PATH=$PATH:/usr/sbin:/sbin
image=$1
work=$(mktemp -d "${TMPDIR:-/tmp}/inspect.XXXXXX")
trap 'rm -rf "$work"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

(cd "$(dirname "$image")" && sha256sum -c --quiet "$(basename "$image").sha256") || fail "checksum"

sfdisk -d "$image" 2> /dev/null | sed -n 's/.*: start= *\([0-9]*\), size= *\([0-9]*\), type=\([0-9a-f]*\)\(.*\)/\1 \2 \3\4/p' > "$work/table"
printf '1 65535 c, bootable\n100352 524288 83\n65536 32768 e\n624640 2689024 5\n626688 32768 83\n659456 32768 83\n692224 524288 83\n' | diff - "$work/table" || fail "partition table"
dd if="$image" of="$work/p1" bs=512 skip=1 count=65535 status=none
dd if="$image" of="$work/p2" bs=1M skip=49 count=256 status=none
dd if="$image" of="$work/kernel" bs=1M skip=306 count=16 status=none
dd if="$image" of="$work/p3" bs=1M skip=32 count=16 status=none
for p in p1 p3; do fsck.fat -n "$work/$p" > "$work/log" || fail "$(cat "$work/log")"; done
# Each file of the system as a number, and a list: mode, owner, size, path, target of a link. The names would not all work on a Mac.
mkdir "$work/files"
python3 -I - "$(dirname "$0")/../../../lib" "$work" <<'P' || fail "the system cannot be read"
import sys
sys.path.insert(0, sys.argv[1])
import squashfs
with open(sys.argv[2] + "/p2", "rb") as f:
    files = squashfs.read(f.read())
with open(sys.argv[2] + "/list", "w") as out:
    for n, path in enumerate(sorted(files), 1):
        mode, data = files[path]
        if path != "/":
            print("%06o 0 0 %d %s" % (mode, len(data), path), file=out)
            with open("%s/files/%d" % (sys.argv[2], n - 1), "wb") as f:
                f.write(data)
P
if command -v unsquashfs > /dev/null; then
	unsquashfs -no-xattrs -q -n -d "$work/other" "$work/p2" > "$work/log" 2>&1 || fail "$(cat "$work/log")"
	(cd "$work/other" && find . -type f -exec sha256sum {} + | sed 's/ \./ /' | LC_ALL=C sort -k 2) > "$work/sums.other"
	awk '/^1/ && $1 ~ /^100/ {print NR, $5}' "$work/list" | while read -r n path; do echo "$(sha256sum < "$work/files/$n" | cut -d ' ' -f 1)  $path"; done | LC_ALL=C sort -k 2 | diff - "$work/sums.other" || fail "unsquashfs reads other files"
	echo "ok: unsquashfs reads the same files"
fi
[ "$(head -c 4 "$work/p2")" = hsqs ] && [ "$(od -An -tu2 -j 20 -N 2 "$work/p2" | tr -d ' ')" = 4 ] || fail "no squashfs with XZ"
echo "ok: checksum, partition table, three file systems"

[ "$(mlabel -s -i "$work/p3" ::)" = " Volume label is GLUUR      " ] || fail "name of the configuration partition: $(mlabel -s -i "$work/p3" ::)"
[ "$(mdir -b -i "$work/p3" :: | LC_ALL=C sort | tr '\n' ' ')" = "::/README.txt ::/gluur.toml.example " ] || fail "files on the configuration partition"
for f in README.txt gluur.toml.example; do
	mcopy -i "$work/p3" "::$f" - | tr -d '\r' | cmp - "$(dirname "$0")/../card/$f" || fail "$f"
done
! mcopy -i "$work/p3" ::gluur.toml.example - | tr -d '\r' | grep -v '^#' | grep . || fail "the example has a setting that works"
echo "ok: configuration partition: a text and an example, no settings"

# fip.bin first and in one piece, as on the stock card
fip=$(mshowfat -i "$work/p1" ::fip.bin)
echo "$fip" | grep -qE '<2-[0-9]+>$' || fail "fip.bin is not in one piece at the start: $fip"
mtype -i "$work/p1" ::manifest.txt > "$work/manifest"
cmp "$work/manifest" "$image.manifest.txt" || fail "manifest beside the image"
size=$((0x$(od -An -tx1 -j 4 -N 4 "$work/kernel" | tr -d ' ')))
{ mcopy -i "$work/p1" ::fip.bin - | sha256sum; head -c "$size" "$work/kernel" | sha256sum; } | cut -d ' ' -f 1 > "$work/two"
for f in fip.bin boot.sd; do
	grep -qxE "$(head -n 1 "$work/two")  (firmware/sg2002/)?$f" "$work/manifest" || fail "$f is not as in the manifest"
	sed -i.old 1d "$work/two"
done
# What an update has
for part in kernel system; do (cd "$(dirname "$image")" && sha256sum -c --quiet "$(basename "$image" .img).$part.sha256") || fail "checksum of $part"; done
head -c "$size" "$work/kernel" | cmp - "${image%.img}.kernel" || fail "the kernel of the update is another one"
head -c "$(wc -c < "${image%.img}.system")" "$work/p2" | cmp - "${image%.img}.system" || fail "the system of the update is another one"
# The mark, as the boot loader reads it: twice, system a, not once
for at in 0 1024; do
	dd if="$image" of="$work/mark" bs=512 skip=$((98304 + at)) count=1 status=none
	tail -c +5 "$work/mark" | tr -s '\0' '\n' | sed 's/^gluur_n=0x[12]$/gluur_n=/' | tr '\n' ' ' | grep -qx 'gluur_mark=1 gluur_n= gluur_keep=a gluur_once=no ' || fail "the mark"
done
[ "$(mtype -i "$work/p1" ::uEnv.txt | tail -c 2 | od -An -tx1 | tr -d ' ')" = 0a00 ] || fail "uEnv.txt needs a zero byte at its end"
echo "ok: kernel, mark and the files of an update"

[ "$(wc -l < "$work/list")" -gt 1000 ] || fail "list of files"
mode() { grep -qE "^$1 0 0 [0-9]+ $2\$" "$work/list" || fail "mode of $2: $(grep " $2\$" "$work/list")"; }
get() { cat "$work/files/$(awk -v p="$1" '$5 == p {print NR}' "$work/list")"; }
release=$(sed -n 's/^kernel: //p' "$work/manifest")
mode 100755 /usr/bin/gluur
get /etc/conf.d/gluur | grep -qx "gluur_usb_id=$(sed -n -e 's/^USB number: \([0-9a-f]*:[0-9a-f]*\)$/\1/p' -e 's/^USB number: none$/none/p' "$work/manifest")" || fail "USB number"
mode 120777 /etc/resolv.conf
[ "$(get /etc/resolv.conf)" = /run/gluur-net/resolv.conf ] || fail "link /etc/resolv.conf"
! grep -E ' /kvmapp|/init.d/S[0-9]' "$work/list" || fail "a part of the stock system"
for role in web video input drive net screen look; do
	get /etc/passwd | grep -q "^gluur-$role:x:810[1-7]:810[1-7]:.*:/sbin/nologin\$" || fail "user gluur-$role"
	get /usr/share/gluur/shadow | grep -q "^gluur-$role:!:" || fail "gluur-$role is not locked"
done
mode 100644 /usr/share/fw_vcodec/coda980.bin
mode 100644 "/lib/modules/$release/extra/soph_mipi_rx.ko"
mode 100755 /etc/init.d/gluur
mode 100755 /usr/lib/gluur/board
mode 100640 /usr/share/gluur/shadow
mode 120777 /etc/shadow
[ "$(get /etc/shadow)" = ../run/gluur-shadow ] || fail "link /etc/shadow"
mode 120777 /etc/runlevels/sysinit/gluur-state
mode 120777 /etc/runlevels/boot/gluur-firewall
mode 100755 /sbin/gluur-card
mode 120777 /etc/kvm
mode 041777 /tmp
mode 040700 /root
mode 120777 /sbin/init
mode 120777 /etc/runlevels/default/gluur-bootlog
mode 120777 /etc/runlevels/default/gluur-data
mode 120777 /etc/runlevels/default/gluur-mdns
mode 120777 /etc/runlevels/default/gluur
mode 100755 /usr/lib/gluur/data
mode 120777 /etc/runlevels/boot/gluur-config
mode 100755 /usr/lib/gluur/config
! grep -E ' /(data|var/lib/gluur)/' "$work/list" || fail "the image has data or a note about it"
sed -n 's/^\([0-9a-f]\{64\}\)  modules\/\(.*\)/\1 \/lib\/modules\/\2/p; s/^\([0-9a-f]\{64\}\)  server\/gluur$/\1 \/usr\/bin\/gluur/p' "$work/manifest" > "$work/sums"
while read -r sum path; do
	[ "$(get "$path" | sha256sum | cut -d ' ' -f 1)" = "$sum" ] || fail "not as in the manifest: $path"
done < "$work/sums"
echo "ok: $(wc -l < "$work/list") files, all of root; $(wc -l < "$work/sums") of them compared with the manifest"

# Nothing secret, nothing that has to differ between devices
! grep -E ' (/etc/ssh/ssh_host_|/root/\.|/etc/kvm/|/device_key|/etc/wpa_supplicant.conf)' "$work/list" || fail "should not be there"
get /usr/share/gluur/shadow | cut -d : -f 2 | grep -qv '^[*!]$' && fail "an account has a password"
printf 'fip.bin\nuEnv.txt\nver\nmanifest.txt\n' > "$work/want"
sed -n 's/^flags: //p' "$work/manifest" | tr ' ' '\n' | grep -vx none >> "$work/want" || :
if grep -q '  authorized_keys$' "$work/manifest"; then echo authorized_keys >> "$work/want"; fi
mdir -b -i "$work/p1" :: | sed 's,^::/,,' | sort > "$work/have"
sort "$work/want" | diff - "$work/have" || fail "files on the first partition"
# WORDS, separated by spaces: names that may not be in the image
for word in ${WORDS:-}; do ! grep -aqi -- "$word" "$image" || fail "the image has a word from WORDS in it"; done
echo "ok: no keys, passwords or Wi-Fi settings; first partition: $(tr '\n' ' ' < "$work/have")"
