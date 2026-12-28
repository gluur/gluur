#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# fip.bin has the form that the chip reads: places, sizes and checksums.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# shellcheck source=../../common/boot.sh
. "$common/boot.sh"
python3 -B "$here/scripts/fipinfo.py" "$B/pkg/fip.bin"
echo "$(stat -c %s "$B/pkg/fip.bin") bytes"
