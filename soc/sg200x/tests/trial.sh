#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Only with VARIANT=trial: a kernel that crashes restarts, and its log stays.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
if [ "${VARIANT:-}" != trial ]; then
	echo "only for VARIANT=trial"
	exit 0
fi
export VM_DIR=$W/vm-trial VM_INIT=$here/tests/trial/init.c VM_TWICE=1
sed 's/panic=-1/panic=3/' "$here/tests/vm/vm.dts" > "$W/trial.dts"
export VM_DTS=$W/trial.dts
vm qemu-system-riscv64 -M virt -cpu thead-c906 -m 1024
sed -n '/^===== crash 1/,/^===== crash 2/p' "$VM_DIR/text" | grep sysrq > /dev/null || {
	echo "the tool does not find the crash"; exit 1; }
sed -n '/^===== all messages/,$p' "$VM_DIR/text" | grep 'Linux version' > /dev/null || {
	echo "the tool does not find all messages"; exit 1; }
# The tool for the card, for any kernel of ours.
# shellcheck disable=SC2086
clang --target="${CROSS_COMPILE%-}" $VM_CFLAGS -static -nostdlib -nostdinc \
	-isystem "$(clang -print-resource-dir)/include" -Os -Wall -Wextra -Werror \
	-fno-stack-protector -fno-builtin -I"$W/linux/tools/include/nolibc" -I"$VM_DIR/headers/include" \
	-fuse-ld=lld -s -o "$W/pkg/trial" "$here/tests/trial/trial.c"
