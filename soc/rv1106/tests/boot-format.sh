#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The first stage has room in the memory of the chip, and U-Boot has the form that it reads.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# shellcheck source=../../common/boot.sh
. "$common/boot.sh"
python3 -B "$here/scripts/check_boot.py" "$B/pkg/spl.bin" "$B/pkg/u-boot.itb"
