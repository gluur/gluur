#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# boot.sd is what U-Boot on the cards can start.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
python3 -B "$here/scripts/check_bootsd.py" "$W/pkg/boot.sd" "$BOARD" "$W/pkg/System.map" "$W/pkg/Image"
