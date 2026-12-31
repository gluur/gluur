#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# The pictures of the boot loader on a panel made of software: the picture, the order of
# the commands and the waiting times. The pictures are in out/rv1106/boot/screens.
# shellcheck disable=SC2034
chip=$1
# shellcheck source=../../common/lib.sh
. "$(dirname "$0")/../../common/lib.sh"
# shellcheck source=../../common/boot.sh
. "$common/boot.sh"
fresh "${B#"$W"/}/screens"
cc -O1 -DCONFIG_SUPPORT_USBPLUG -Wall -Wextra -Werror -I"$here/boot/board" -o "$B/glass" "$here/tests/boot-screen/glass.c" "$here/boot/board/panel.c"
python3 -B "$here/tests/boot-screen/pictures.py" "$B/glass" "$here/boot/board/pictures.bin" "$here/boot/board/usb-pictures.bin" "$B/screens"
cc -O1 -Wall -Wextra -Werror -I"$here/boot/board" -o "$B/bus" "$here/tests/boot-screen/bus.c" "$here/boot/board/which.c"
"$B/bus"
