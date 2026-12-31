#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The program that unpacks the kernel: right data comes out as it was, and damaged data
# makes it stop, without a read or write outside its places.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
fresh loader-test
clang --target=x86_64-linux-gnu -O1 -g -Wall -Wextra -Werror -o "$W/loader-test/unpack" \
	"$here/tests/loader/unpack.c" "$here/loader/unpack.c"
"$W/loader-test/unpack" "$W/bootsd/kernel" "$W/bootsd/Image"
