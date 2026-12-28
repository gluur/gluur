#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The numbers and sizes of the driver calls are those that the server uses.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
fresh abi
cp "$here"/tests/abi/* "$W/abi/"
OSDRV=$W/osdrv strict abi kmake KCFLAGS=-Werror M="$W/abi" abi.o
echo "$(grep -cE '^(NUMBER|SIZE|AT)\(' "$here/tests/abi/abi.c") numbers and sizes"
