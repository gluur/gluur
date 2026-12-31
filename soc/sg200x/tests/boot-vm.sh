#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# U-Boot with the start commands of our fip.bin starts boot.sd from a card in QEMU. It
# is another build of the same source, for the devices of QEMU. The programs in fip.bin
# need the hardware: the first stage sets up the memory, and OpenSBI starts with the
# serial port of the chip.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# shellcheck source=../../common/boot.sh
. "$common/boot.sh"
o=$B/vm t=$here/tests/boot-vm
boot_qemu
fresh "${o#"$W"/}"
python3 -B "$top/images/nanokvm/tests/uboot.py" commands "$B/pkg/fip.bin" > "$o/commands"
boot_source u-boot "$o/source"
CROSS_COMPILE=$BOOT_CROSS HOST_INCLUDE=$tools/usr/include:$tools/usr/include/x86_64-linux-gnu \
	HOST_LIB=$tools/usr/lib/x86_64-linux-gnu \
	"$top/images/nanokvm/tests/uboot.sh" "$o/source" "$o/commands" "$o/uboot" > "$o/uboot.log" 2>&1 ||
	{ tail -20 "$o/uboot.log"; exit 1; }
"${BOOT_CROSS}gcc" -march=rv64imafdc -mabi=lp64d -mcmodel=medany -Os -Wall -Wextra -Werror \
	-ffreestanding -fno-builtin -nostdlib -static -Wl,-Ttext=0x80200000,--build-id=none \
	-o "$o/kernel.elf" "$t/kernel.S" "$t/kernel.c"
"${BOOT_CROSS}objcopy" -O binary "$o/kernel.elf" "$o/Image"
# The loader is a part of the kernel build, with its compiler.
(PATH=$tcbin:$W/tools/usr/bin:$PATH LD_LIBRARY_PATH=$W/tools/usr/lib/x86_64-linux-gnu
	loader "$o" "$o/Image" "$o/kernel")
echo | gzip -n > "$o/boot.cpio.gz"
sed "s/@BOARD@/$BOARD/g" "$here/kernel/boot.its.in" > "$o/boot.its"
# Also the kernel of the package, if there is one
if [ -e "$W/bootsd/kernel" ]; then
	mkdir "$o/linux"
	cp "$W/bootsd/kernel" "$o/boot.cpio.gz" "$o/boot.its" "$o/linux/"
fi
q=$W/boot-qemu
LD_LIBRARY_PATH=$q/usr/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH \
	python3 -B "$t/start.py" "$o" "$q/usr/bin/qemu-system-riscv64" "$q/usr/share/qemu"
LD_LIBRARY_PATH=$q/usr/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH \
	python3 -B "$t/card.py" "$o" "$q/usr/bin/qemu-system-riscv64" "$q/usr/share/qemu"
