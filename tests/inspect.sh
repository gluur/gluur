#!/bin/sh
# Looks inside a finished image with other tools than those that made it.
#
#   tests/inspect.sh IMAGE
#
# Needs sfdisk, mtools, fsck.fat, e2fsprogs. Nothing is mounted.
set -eu
PATH=$PATH:/usr/sbin:/sbin
image=$1
work=$(mktemp -d "${TMPDIR:-/tmp}/inspect.XXXXXX")
trap 'rm -rf "$work"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

(cd "$(dirname "$image")" && sha256sum -c --quiet "$(basename "$image").sha256") || fail "checksum"

sfdisk -d "$image" 2> /dev/null | sed -n 's/.*: start= *\([0-9]*\), size= *\([0-9]*\), type=\([0-9a-f]*\)\(.*\)/\1 \2 \3\4/p' > "$work/table"
printf '1 65535 c, bootable\n65536 4194304 83\n' | diff - "$work/table" || fail "partition table"
dd if="$image" of="$work/p1" bs=512 skip=1 count=65535 status=none
dd if="$image" of="$work/p2" bs=1M skip=32 conv=sparse status=none
fsck.fat -n "$work/p1" > "$work/log" || fail "$(cat "$work/log")"
e2fsck -fn "$work/p2" > "$work/log" 2>&1 || fail "$(cat "$work/log")"
! dumpe2fs -h "$work/p2" 2> /dev/null | grep -E 'features.*orphan_file' || fail "a feature that kernel 5.10 does not know"
echo "ok: checksum, partition table, both file systems"

# fip.bin first and in one piece, as on the stock card
fip=$(mshowfat -i "$work/p1" ::fip.bin)
echo "$fip" | grep -qE '<2-[0-9]+>$' || fail "fip.bin is not in one piece at the start: $fip"
mtype -i "$work/p1" ::manifest.txt > "$work/manifest"
cmp "$work/manifest" "$image.manifest.txt" || fail "manifest beside the image"
for f in fip.bin boot.sd; do
	sum=$(mcopy -i "$work/p1" "::$f" - | sha256sum | cut -d ' ' -f 1)
	grep -qxF "$sum  $f" "$work/manifest" || fail "$f is not as in the manifest"
done

# Every inode: mode, owner, size, path
walk() {
	debugfs -R "ls -p $1" "$work/p2" 2> /dev/null | while IFS=/ read -r _ _ mode uid gid name size _; do
		case "$name" in '' | . | ..) continue ;; esac
		echo "$mode $uid $gid ${size:-0} ${1%/}/$name"
		case "$mode" in 04*) walk "${1%/}/$name" ;; esac
	done
}
walk / > "$work/list"
[ "$(wc -l < "$work/list")" -gt 1000 ] || fail "list of files"
! awk '$2 != 0 || $3 != 0' "$work/list" | grep . || fail "not owned by root"
mode() { grep -qE "^$1 0 0 [0-9]+ $2\$" "$work/list" || fail "mode of $2: $(grep " $2\$" "$work/list")"; }
get() { debugfs -R "cat $1" "$work/p2" 2> /dev/null; }
release=$(sed -n 's/^kernel: //p' "$work/manifest")
mode 100755 /kvmapp/server/NanoKVM-Server
mode 100755 /kvmapp/kvm_system/kvm_system
mode 100644 /kvmapp/server/web/index.html
mode 100644 /usr/share/fw_vcodec/coda980.bin
mode 100644 "/lib/modules/$release/extra/soph_mipi_rx.ko"
mode 100755 /etc/init.d/gluur
mode 100755 /usr/lib/gluur/board
mode 100640 /etc/shadow
mode 041777 /tmp
mode 040700 /root
mode 120777 /sbin/init
mode 120777 /etc/runlevels/default/gluur-bootlog
mode 120777 /etc/runlevels/default/gluur-data
mode 100755 /usr/lib/gluur/data
! grep -E ' /(data|var/lib/gluur)/' "$work/list" || fail "the image has data or a note about it"
sed -n 's/^\([0-9a-f]\{64\}\)  modules\/\(.*\)/\1 \/lib\/modules\/\2/p; s/^\([0-9a-f]\{64\}\)  server\/\(.*\)/\1 \/kvmapp\/server\/\2/p' "$work/manifest" > "$work/sums"
while read -r sum path; do
	[ "$(get "$path" | sha256sum | cut -d ' ' -f 1)" = "$sum" ] || fail "not as in the manifest: $path"
done < "$work/sums"
echo "ok: $(wc -l < "$work/list") files, all of root; $(wc -l < "$work/sums") of them compared with the manifest"

# Nothing secret, nothing that has to differ between devices
! grep -E ' (/etc/ssh/ssh_host_|/root/\.|/etc/kvm/|/device_key|/etc/wpa_supplicant.conf|/etc/hostapd.conf)' "$work/list" || fail "should not be there"
get /etc/shadow | cut -d : -f 2 | grep -qv '^[*!]$' && fail "an account has a password"
printf 'fip.bin\nboot.sd\nver\nmanifest.txt\n' > "$work/want"
sed -n 's/^flags: //p' "$work/manifest" | tr ' ' '\n' | grep -vx none >> "$work/want" || :
if grep -q '  authorized_keys$' "$work/manifest"; then echo authorized_keys >> "$work/want"; fi
mdir -b -i "$work/p1" :: | sed 's,^::/,,' | sort > "$work/have"
sort "$work/want" | diff - "$work/have" || fail "files on the first partition"
echo "ok: no keys, passwords or Wi-Fi settings; first partition: $(tr '\n' ' ' < "$work/have")"
