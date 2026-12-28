#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Every device that a device tree turns on has a driver in the kernel or a module.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
shopt -s nullglob # not every chip has drivers of its own
for b in $BOARDS; do
	python3 -B "$common/check_dt.py" "$W/out/$DTS/$b.dtb" "$W/out" "$W"/ko/*.ko
done
