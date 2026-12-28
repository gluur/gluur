#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Puts a system on a NanoKVM by hand, over SSH as root, for a device whose own system cannot install updates.
#
#     tools/install-over-ssh.sh [--restart] NAME ROOT@ADDRESS [SSH OPTIONS]
#
# NAME.kernel and NAME.system are files from build-image.sh. They go to the places of the system that does not run; the one that runs, the
# settings and the images are not touched. The checksums are compared with what the card has. Then the new system is chosen for one start
# only. Without --restart the device goes on, and the new system starts at the next restart.
#
# It is a trial like after every update: the new system stays if its server starts. If not, the device goes back to the system before,
# after 15 minutes at most. The device must have an administrator: without one the new system does not stay.
# This checks no signature. Use only files that you built, or whose checksums you know.
set -euo pipefail
restart=no
[ "${1:-}" != --restart ] || { restart=yes; shift; }
[ $# -ge 2 ] || { sed -n '2,/^set/s/^# \{0,1\}//p' "$0"; exit 2; }
name=$1 to=$2
shift 2
[ -s "$name.kernel" ] && [ -s "$name.system" ] || { echo "no $name.kernel or $name.system" >&2; exit 1; }
work=$(mktemp -d /tmp/gluur.XXXXXX)
# One connection for all steps, so that the password is needed once
# shellcheck disable=SC2029 # the words are filled in here, on purpose
remote() { ssh "${options[@]}" "$to" "$@"; }
options=("$@" -o ControlMaster=auto -o "ControlPath=$work/c" -o ControlPersist=120)
trap 'ssh "${options[@]}" -O exit "$to" 2> /dev/null || :; rm -rf "$work"' EXIT
sum() { if command -v sha256sum > /dev/null; then sha256sum; else shasum -a 256; fi < "$1" | cut -d ' ' -f 1; }

case ${name##*/} in
gluur-nanokvm-lite-*) kind=nanokvm-lite ;;
gluur-nanokvm-*) kind=nanokvm ;;
*) echo "for which device is $name?" >&2; exit 1 ;;
esac

# shellcheck disable=SC2016 # that is for the device
places=$(remote "kind=$kind"'
	stop() { echo "stopped: $*" >&2; exit 1; }
	. /usr/lib/gluur/common.sh
	set -eu
	case $(marked_board || :) in nanokvm-lite) mine=nanokvm-lite ;; *) mine=nanokvm ;; esac
	[ "$kind" = "$mine" ] || stop "this device needs a system for $mine"
	line=$(cat /proc/cmdline)
	case " $line " in *" gluur.system=a "*) runs=a k=6 s=7 ks=659456 ss=692224 ;; *" gluur.system=b "*) runs=b k=5 s=2 ks=626688 ss=100352 ;; *) stop "it is not clear which system runs" ;; esac
	case " $line " in *" gluur.start=kept "*) ;; *) stop "the system that runs is on trial itself; try again when the page is there" ;; esac
	[ "$(gluur-card mark | cut -d " " -f 2)" = "$runs" ] || stop "the mark names another system than the one that runs"
	gluur-card mark "$runs" no
	at() { echo "$(cat "/sys/class/block/mmcblk0p$1/start") $(cat "/sys/class/block/mmcblk0p$1/size")"; }
	[ "$(at $k)" = "$ks 32768" ] && [ "$(at $s)" = "$ss 524288" ] || stop "the partitions are not the expected ones"
	! grep -q "^/dev/mmcblk0p[$k$s] " /proc/mounts || stop "the other system is in use"
	echo "$runs $k $s $(cat /etc/gluur-system-version)"' < /dev/null) || exit 1
read -r runs k s version <<< "$places"
echo "system $runs runs, version $version"

put() { # file, partition, largest size
	size=$(wc -c < "$1" | tr -d ' ') want=$(sum "$1")
	[ "$size" -le "$3" ] || { echo "$1 is too large" >&2; exit 1; }
	echo "writing ${1##*/} to partition $2"
	remote "dd of=/dev/mmcblk0p$2 bs=1M conv=fsync 2> /dev/null" < "$1"
	# From the card and not from memory
	got=$(remote "sync; echo 3 > /proc/sys/vm/drop_caches; head -c $size /dev/mmcblk0p$2 | sha256sum" < /dev/null | cut -d ' ' -f 1)
	[ "$got" = "$want" ] || { echo "stopped: the card has something else in partition $2. System $runs stays." >&2; exit 1; }
}
put "$name.system" "$s" $((256 << 20))
put "$name.kernel" "$k" $((16 << 20))
remote "gluur-card mark $runs yes && sync && gluur-card mark" < /dev/null
if [ $restart = yes ]; then
	remote "(sleep 2; reboot) < /dev/null > /dev/null 2>&1 &" < /dev/null
	echo "The device restarts with the new system. It stays if its server starts; if not, version $version comes back, after 15 minutes at most."
else
	echo "The next restart starts the new system. To take that back: gluur-card mark $runs no"
fi
