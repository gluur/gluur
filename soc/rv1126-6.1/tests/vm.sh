#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The kernel starts in QEMU and runs programs.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
vm qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a53 -m 512
