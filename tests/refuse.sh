#!/bin/sh
# Inputs that must not become an image.
#
#   tests/refuse.sh INPUTS     (complete, --test is used; copied, not changed)
set -eu
top=$(cd "$(dirname "$0")/.." && pwd)
inputs=$(cd "$1" && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/refuse.XXXXXX")
trap 'rm -rf "$work"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
count=0
option=--test

refused() { # words of the message
	# shellcheck disable=SC2086
	if "$top/build-image.sh" $option "$work/in" "$work/x.img" > "$work/log" 2>&1; then fail "accepted, should say: $1"; fi
	grep -qF "$1" "$work/log" || fail "should say \"$1\": $(cat "$work/log")"
	[ ! -e "$work/x.img" ] || fail "left an image: $1"
	count=$((count + 1))
}
fresh() {
	rm -rf "$work/in"
	cp -R "$inputs" "$work/in"
	release=$(ls "$work/in/modules")
}
patch() { # file, old, new of the same length
	python3 -I -c 'import sys
p, a, b = sys.argv[1], sys.argv[2].encode(), sys.argv[3].encode()
d = open(p, "rb").read()
assert len(a) == len(b) and a in d, "nothing to change"
open(p, "wb").write(d.replace(a, b, 1))' "$@"
}

for f in fip.bin boot.sd coda980.bin server/NanoKVM-Server; do
	fresh; rm "$work/in/$f"; refused "missing in the inputs: $f"
done
fresh; rm "$work/in/server/web/index.html"; refused "missing in the inputs: server/web/index.html"
fresh; rm "$work"/in/gluur-alpine-*; refused "there must be one gluur-alpine-*.tar.gz"
fresh; for f in "$work"/in/gluur-alpine-*; do head -c 1000000 "$f" > "$work/x"; mv "$work/x" "$f"; done; refused "is damaged"
fresh; mv "$work/in/modules/$release" "$work/in/modules/5.10.4-other"; refused "boot.sd has kernel $release, modules/ has 5.10.4-other"
fresh; patch "$work/in/modules/$release/extra/soph_vi.ko" "vermagic=5.10" "vermagic=5.11"; refused "soph_vi.ko is for kernel 5.11"
fresh; mv "$work/in/modules/$release/extra/nk_srtp.ko" "$work/in/"; patch "$work/in/nk_srtp.ko" "vermagic=5.10" "vermagic=5.11"
refused "nk_srtp.ko is for kernel 5.11"
fresh; cp "$work/in/modules/$release/extra/nk_srtp.ko" "$work/in/"; refused "keep one"
fresh; rm "$work/in/modules/$release/extra/soph_vc_driver.ko"; refused "missing in modules/: soph_vc_driver.ko"
fresh; patch "$work/in/boot.sd" "config-sg2002_licheervnano_sd" "config-sg2002_licheervnano_xx"; refused "no configuration"
fresh; patch "$work/in/boot.sd" "PREEMPT" "preempt"; refused "wrong checksum"
fresh; head -c 5000000 "$work/in/boot.sd" > "$work/x"; mv "$work/x" "$work/in/boot.sd"; refused "cut off"
fresh; head -c 5000000 /dev/zero >> "$work/in/boot.sd"; refused "U-Boot has room for"
fresh; head -c 2000000 /dev/zero > "$work/in/fip.bin"; refused "fip.bin has 2000000 bytes"
fresh; echo "no-such-flag" > "$work/in/flags"; refused "unknown flag"
fresh; echo "hello" > "$work/in/authorized_keys"; refused "not a public key"
fresh; ssh-keygen -q -t ed25519 -N '' -f "$work/k"; cp "$work/k" "$work/in/authorized_keys"; refused "PRIVATE key"
fresh; cp "$work/in/fip.bin" "$work/in/server/NanoKVM-Server"; refused "not a riscv64 program"
fresh; cp "$work/in/server/NanoKVM-Server" "$work/in/server/gluur"; refused "keep one"
fresh; rm "$work/in/server/NanoKVM-Server"; cp "$work/in/fip.bin" "$work/in/server/gluur"; refused "server/gluur is not a riscv64 program"
fresh; echo 1234:abcd > "$work/in/usb-id"; refused "only for the Rust server"
rust() { fresh; mv "$work/in/server/NanoKVM-Server" "$work/in/server/gluur"; }
rust; echo 1234 > "$work/in/usb-id"; refused "must be like"
for id in 1209:0001 1209:0010; do rust; echo $id > "$work/in/usb-id"; refused "may not be in a released image"; done
rust; echo 1209:0001 > "$work/in/usb-id"; echo "for tests" > "$work/in/private-image"
"$top/build-image.sh" $option "$work/in" "$work/x.img" > "$work/log" || fail "private image: $(cat "$work/log")"
grep -q "PRIVATE IMAGE.*1209:0001" "$work/log" || fail "the builder does not say that the image is private"
grep -q "^PRIVATE IMAGE" "$work/x.img.manifest.txt" || fail "the manifest does not say that the image is private"
rm "$work"/x.img*
fresh; echo x > "$work/in/fip.bin"
# A repository with a version of its own, because this copy may have none.
git init -q "$work/git"
commit() { git -C "$work/git" -c user.name=test -c user.email=test@localhost -c commit.gpgsign=false commit -q --allow-empty -m test; }
commit
git -C "$work/git" -c tag.gpgsign=false tag v0.0.1-dev.2
export GIT_DIR="$work/git/.git" GIT_WORK_TREE="$work/git"
named() { # device, words of the message
	if "$top/build-image.sh" "$work/in" "$1" "$work/out" > "$work/log" 2>&1; then fail "accepted, should say: $2"; fi
	grep -qF "$2" "$work/log" || fail "should say \"$2\": $(cat "$work/log")"
	[ -z "$(ls "$work/out" 2>/dev/null)" ] || fail "left an image: $2"
	count=$((count + 1))
}
named sg2002 "not a boot loader"
for device in SG2002 sg2002_x x.img -; do named "$device" "$([ "$device" = - ] && echo usage || echo "DEVICE must be the slug")"; done
# The name of an image, at a tag, after it, and with changes
name() { # expected, as a pattern
	got=$(cd "$top/lib" && python3 -B -c 'import image; print(image.image_name("sg2002"))') || fail "no name"
	echo "$got" | grep -qxE "gluur-sg2002-$1\\.img" || fail "name of the image: $got, not $1"
}
name '0\.0\.1-dev\.2'
echo a > "$work/git/file"; git -C "$work/git" add file
name '0\.0\.1-dev\.2\+dirty'
commit
name '0\.0\.1-dev\.2\+1\.g[0-9a-f]+'
echo b > "$work/git/file"
name '0\.0\.1-dev\.2\+1\.g[0-9a-f]+\.dirty'
echo "ok: the version of the image comes from the Git tag, and commits after it do not make it older"
echo "ok: $count wrong inputs are refused, each with its reason"
