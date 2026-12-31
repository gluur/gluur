#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Builds the kernel for the tests in QEMU: the source and the options of the kernel for the board, and only what the machine of QEMU needs.
#
#     images/nanokvm/tests/kernel.sh SOURCE CONFIG OUT [MAKE ARGUMENTS]
#
# SOURCE is the folder "linux" of a build by soc/build.sh, or of the older kernel in gluur/linux-sg2002. CONFIG is the configuration of the same build.
# MORE names further options, for a test that needs a device of its own. MORE=computer is for eject.py and by_hand.py. With Clang, MAKE ARGUMENTS are
# LLVM=1 LLVM_IAS=1. The result is OUT/arch/riscv/boot/Image. kernel.py says what may differ.
#
# With Linux 7 the watchdog of QEMU, an Intel 6300ESB, takes the place of that of the chip: it runs from the start of its driver on, and stays on
# during a restart. SOURCE is not changed: it is taken from a copy of its driver.
#
# Of Linux 5.10 two headers differ. The chip has bits of its own in its page tables, and QEMU stops at them. And the board clears its TLB with one write to
# a register that QEMU does not have. Without that option the source clears page by page, which takes QEMU minutes for the memory of a BPF
# program. So the test kernel clears all with one instruction there, too. A single page is still cleared alone, which is faster in QEMU.
set -euo pipefail
[ $# -ge 3 ] || { sed -n '2,/^set/s/^# \{0,1\}//p' "$0"; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
source=$(cd "$1" && pwd) config=$(realpath "$2")
mkdir -p "$3" && out=$(cd "$3" && pwd)
shift 3
export ARCH=riscv CROSS_COMPILE=${CROSS_COMPILE:-riscv64-linux-gnu-} KBUILD_BUILD_USER=test KBUILD_BUILD_HOST=test LOCALVERSION=
python3 -I "$here/kernel.py" options > "$out/more"
cd "$out"
mkdir -p qemu/asm
if grep -q '_PAGE_SHARE' "$source/arch/riscv/include/asm/pgtable-bits.h"; then
	sed -E 's/^(#define _PAGE_(SEC|SHARE|BUF|CACHE|SO)[[:space:]]).*/\1 0UL/' "$source/arch/riscv/include/asm/pgtable-bits.h" > qemu/asm/pgtable-bits.h
	[ "$(grep -c ' 0UL$' qemu/asm/pgtable-bits.h)" = 5 ] || { echo "error: the bits of the page tables are not where they should be" >&2; exit 1; }
	sed -e '/flush_tlb_kernel_range/,$s/^#ifdef CONFIG_NO_SFENCE_VMA$/#if 1/' -e 's/csr_write(CSR_SMCIR, 1 << 26);/__asm__ __volatile__ ("sfence.vma" : : : "memory");/' \
		"$source/arch/riscv/include/asm/tlbflush.h" > qemu/asm/tlbflush.h
	[ "$(grep -c '^#if 1$' qemu/asm/tlbflush.h) $(grep -c CSR_SMCIR qemu/asm/tlbflush.h)" = "1 0" ] || { echo "error: the TLB is not cleared as it should be" >&2; exit 1; }
else
	# "make" takes a file in the folder of the results before that in the source.
	mkdir -p drivers/watchdog
	echo "# CONFIG_SOFT_WATCHDOG is not set" >> more
	sed -e '/watchdog_stop_on_reboot(&edev->wdd);/d' -e '/^\tesb_initdevice(edev);/a\
	esb_timer_set_heartbeat(\&edev->wdd, edev->wdd.timeout);\
	esb_timer_start(\&edev->wdd);\
	set_bit(WDOG_HW_RUNNING, \&edev->wdd.status);' "$source/drivers/watchdog/i6300esb.c" > drivers/watchdog/i6300esb.c
	[ "$(grep -c 'WDOG_HW_RUNNING\|stop_on_reboot' drivers/watchdog/i6300esb.c)" = 1 ] || { echo "error: the driver of the watchdog is not as it should be" >&2; exit 1; }
fi
cc=${CROSS_COMPILE}gcc
case " $* " in *" LLVM=1 "*) cc=clang ;; esac
set -- "$@" CC="$cc -I$out/qemu"
"$source/scripts/kconfig/merge_config.sh" -m -O "$out" "$config" more > /dev/null
make -C "$source" O="$out" -j "${JOBS:-4}" "$@" olddefconfig > /dev/null
python3 -I "$here/kernel.py" "$out/.config" "$config"
make -C "$source" O="$out" -j "${JOBS:-4}" "$@" Image
