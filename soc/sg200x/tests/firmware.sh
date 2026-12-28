#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The encoder firmware is the one in the images, which was tested on the boards.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
cmp "$W/pkg/coda980.bin" "$top/firmware/sg2002/fw_vcodec/coda980.bin"
echo "the same as in firmware/sg2002"
