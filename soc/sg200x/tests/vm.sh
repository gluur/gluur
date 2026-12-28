#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The kernel starts in QEMU, and the drivers take the calls of the server.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
vm qemu-system-riscv64 -M virt -cpu thead-c906 -m 1024
