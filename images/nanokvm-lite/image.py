# SPDX-License-Identifier: BSD-3-Clause
"""Complete system for the NanoKVM Lite: the image `nanokvm` with a mark. See README.md."""
import dataclasses

import define

BASE = define.load("nanokvm")
IMAGE = dataclasses.replace(BASE.IMAGE, boards=("NanoKVM Lite",))
prepare = BASE.prepare


def assemble(b):
    BASE.assemble(b, "none")
    # The hardware looks like that of a Cube, so this file says what it is: `marked_board` in the `alpine` repository.
    b.system.add("/etc/gluur-board", b"nanokvm-lite\n")
