#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The kernel starts in QEMU, and the drivers of the chip load.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# So much memory that it reaches to the end of the address space, where the chip
# has its registers. Linux only gets the first 256 MB, and QEMU takes no more than
# it uses.
vm qemu-system-arm -M virt,highmem=off,gic-version=2 -cpu cortex-a7 -m 3072
