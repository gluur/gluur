#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The kernel starts in QEMU, and the drivers of the chip start.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# What the chip answers while Linux starts, on a processor of its own.
at=0xbfff0000
clang --target=aarch64-linux-gnu -Os -Wall -Werror -ffreestanding -nostdlib -static \
	-mgeneral-regs-only -mstrict-align -fno-stack-protector -fuse-ld=lld \
	-Wl,--section-start=.start=$at,-Ttext=0xbfff1000,--oformat=binary \
	-o "$W/chip.bin" "$here/tests/vm/chip.c"
# Linux gets the first 512 MB. The registers of the chip are above, see vm.dts;
# QEMU takes no more memory than it uses.
vm qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a53 -smp 3 -m 2048 \
	-device "loader,file=$W/chip.bin,addr=$at,cpu-num=0,force-raw=on"
