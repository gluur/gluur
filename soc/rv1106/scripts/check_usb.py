#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Checks the helper for installing over USB: check_usb.py USB.BIN"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib"))
import fit  # noqa: E402
import boot_screens  # noqa: E402

with open(sys.argv[1], "rb") as f:
    data = f.read()
# The chip runs it from its first byte: a branch.
if data[3] != 0xea or len(data) > 1 << 20:
    sys.exit("not a program for the chip")
# The place for the board and the size, empty: see board/usb.c
at = [m.start() for m in re.finditer(re.escape(b"GLUUR-USB-BOARD:"), data)]
if len(at) != 1 or at[0] % 16 or any(data[at[0] + 16:at[0] + 48]):
    sys.exit("no empty place for the board: %s" % at)
# Its own device tree is at the end.
trees = [m.start() for m in re.finditer(b"\xd0\x0d\xfe\xed", data)]
trees = [t for t in trees if 0 <= len(data) - t - struct.unpack(">I", data[t + 4:t + 8])[0] < 8]
if len(trees) != 1:
    sys.exit("no device tree at the end")
nodes = fit.nodes(data[trees[0]:])
if nodes["/mmc@ffaa0000"]["status"] != b"disabled\0" or nodes["/mmc@ffa90000"].get("status") == b"disabled\0":
    sys.exit("not only the storage of the board")
boot_screens.check(nodes)
# Whatever a display refers to has to be there: the build leaves out what has no mark.
places = {struct.unpack(">I", n["phandle"])[0]: n for n in nodes.values() if "phandle" in n}
for path, node in nodes.items():
    if not path.startswith("/gluur-screen-") and not (path.startswith("/pwm@") and node["status"] == b"okay\0"):
        continue
    if node.get("pinctrl-names") not in (b"default\0", b"active\0"):
        sys.exit("%s: no pins" % path)
    for group in boot_screens.cells(node, "pinctrl-0"):
        pins = boot_screens.cells(places[group], "rockchip,pins")
        if any(pull not in places for pull in pins[3::4]):
            sys.exit("%s: a pin without its settings" % path)
for text in b"GLUURPIC", b"Gluur PicoKVM\0", b"Gluur JetKVM\0":
    if text not in data:
        sys.exit("missing: %r" % text)
print("helper for USB: %d bytes" % len(data))
