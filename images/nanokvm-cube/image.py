# SPDX-License-Identifier: BSD-3-Clause
"""Complete system for the NanoKVM Cube: the image `nanokvm`, whose boot loader knows the display. See README.md."""
import dataclasses

import define

BASE = define.load("nanokvm")
IMAGE = dataclasses.replace(BASE.IMAGE, boards=("NanoKVM Cube",))
prepare = BASE.prepare


def assemble(b):
    BASE.assemble(b, "cube")
