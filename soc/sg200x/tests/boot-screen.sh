#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The screens of the boot loader on a display made of software: the picture, the time, and
# what happens without a display. The pictures are in out/sg200x/boot/screens.
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# shellcheck source=../../common/boot.sh
. "$common/boot.sh"
fresh "${B#"$W"/}/screens"
cc -O1 -Wall -Wextra -Werror -I"$here/boot/board" -I"$common/boot-screen" \
	-o "$B/glass" "$here/tests/boot-screen/glass.c" "$here/boot/board/screen.c" "$common"/boot-screen/*.c
python3 -B "$here/tests/boot-screen/pictures.py" "$B/glass" "$B/screens"
