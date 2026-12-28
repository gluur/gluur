#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The files are those in CHIP/boot/sha256sums, and none names the machine that built it.
chip=$1
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
# shellcheck source=../boot.sh
. "$common/boot.sh"
cd "$B/pkg"
sha256sum -c --quiet SHA256SUMS
sha256sum -c --quiet "$here/boot/sha256sums"
if grep -lF "$W" -- *; then echo "files name the build directory"; exit 1; fi
echo "$(wc -l < "$here/boot/sha256sums") files as expected"
