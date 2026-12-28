#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""make-st7789v.py FILE: writes gluur,st7789v.bin, the commands that start the panel of the JetKVM and the PicoKVM.

The form is the one that the driver panel-mipi-dbi of Linux describes in its source. The names and meanings of the commands are in the data sheet of
the ST7789V by Sitronix. The values are for this kind of glass; the original kernels of both devices send the same ones."""
import sys

EXIT_SLEEP, INVERT, ON, MODE, FORMAT = 0x11, 0x21, 0x29, 0x36, 0x3A
PAUSE = 0x00  # Not sent: the driver waits for so many milliseconds.

COMMANDS = [
    (EXIT_SLEEP,),
    (PAUSE, 120),
    (MODE, 0x00),  # Nothing turned or mirrored, red first. Our server turns the picture.
    (FORMAT, 0x05),  # 16 bits per pixel
    (0xB2, 0x05, 0x05, 0x00, 0x33, 0x33),  # PORCTRL, porch
    (0xB7, 0x75),  # GCTRL, gate voltages
    (0xC2, 0x01, 0xFF),  # VDVVRHEN, take the next two from here
    (0xC3, 0x13),  # VRHS
    (0xC4, 0x20),  # VDVS
    (0xBB, 0x22),  # VCOMS
    (0xC5, 0x20),  # VCMOFSET
    (0xD0, 0xA4, 0xA1),  # PWCTRL1, power
    (0xE0, 0xD0, 0x05, 0x0A, 0x09, 0x08, 0x05, 0x2E, 0x44, 0x45, 0x0F, 0x17, 0x16, 0x2B, 0x33),  # PVGAMCTRL
    (0xE1, 0xD0, 0x05, 0x0A, 0x09, 0x08, 0x05, 0x2E, 0x43, 0x45, 0x0F, 0x16, 0x16, 0x2B, 0x33),  # NVGAMCTRL
    (INVERT,),  # This glass shows everything inverted without it.
    (ON,),
]


def data():
    out = b"MIPI DBI".ljust(15, b"\0") + bytes([1])
    for command, *values in COMMANDS:
        out += bytes([command, len(values), *values])
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], "wb") as f:
        f.write(data())
