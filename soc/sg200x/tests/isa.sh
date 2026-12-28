#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# No instruction that the C906 core does not have.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
mapfile -t ko < <(find "$W/pkg" -name '*.ko')
python3 -B "$here/scripts/isa_scan.py" --selftest "$W/out/vmlinux" "${ko[@]}"
