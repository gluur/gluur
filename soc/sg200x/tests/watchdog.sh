#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The watchdog: started by the first instructions, fed by the driver for a while,
# then by a program.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# It runs already when the driver starts, with a time of 1.3 seconds, as if the first
# instructions had started it. They write to its real address, where this machine has
# nothing. QEMU makes a note of each fault.
export VM_DIR=$W/vm-watchdog VM_INIT=$here/tests/watchdog/init.c VM_TWICE=1
sed 's/loglevel=8/& watchdog.open_timeout=10/; /watchdog@3010000/d' \
	"$here/tests/vm/vm.dts" > "$W/watchdog.dts"
export VM_DTS=$W/watchdog.dts
vm qemu-system-riscv64 -M virt -cpu thead-c906 -m 1024 \
	-device loader,addr=0x93010000,data=0x11,data-len=4 \
	-device loader,addr=0x93010004,data=0x99,data-len=4 \
	-d int -D "$W/watchdog.qemu"
# Two starts.
for a in 4 0 c; do
	[ "$(grep -c "tval:0x000000000301000$a, desc=fault_store" "$W/watchdog.qemu")" = 2 ] || {
		echo "the first instructions do not write to 0x301000$a"; exit 1; }
done
