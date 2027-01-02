#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# A second build in another directory gives the same files. Takes as long as the
# first one.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
fresh second
# Everything is compiled anew: a cache would only give back the files of the first build.
COMPILER_CACHE= WORK=$W/second DOWNLOADS=$DL "$soc/build.sh" "$chip" all > "$W/second.log" 2>&1 || {
	tail -20 "$W/second.log"; exit 1; }
diff "$W/pkg/SHA256SUMS" "$W/second/pkg/SHA256SUMS"
echo "$(wc -l < "$W/pkg/SHA256SUMS") files are the same"
