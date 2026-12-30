#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Checks the boot loader of the RV1106: check_boot.py SPL.BIN U-BOOT.ITB"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib"))
import fit  # noqa: E402
import boot_screens  # noqa: E402

with open(sys.argv[1], "rb") as f:
    spl = f.read()
with open(sys.argv[2], "rb") as f:
    blob = f.read()
if not 0 < len(spl) <= 160 << 10:
    sys.exit("the first stage has %d bytes" % len(spl))

# The programs stand behind the tree, from the next 512 bytes on.
tree = fit.nodes(blob)
base = struct.unpack(">I", blob[4:8])[0] + 511 & ~511
for path, node in tree.items():
    if "data-offset" in node:
        at, size = (struct.unpack(">I", node[k])[0] for k in ("data-offset", "data-size"))
        node["data"] = blob[base + at:base + at + size]
        if len(node["data"]) != size:
            sys.exit("cut off: " + path)
hashes = [p for p in tree if "/hash" in p]
fit.verify(tree)
uboot = tree["/images/uboot"]
if len(hashes) != 2 or struct.unpack(">I", uboot["load"])[0] != 0x200000:
    sys.exit("not the form of u-boot.its")

# The first stage takes U-Boot first from the storage that the chip started from.
if spl.count(b"same-as-spl\0/mmc@ffaa0000\0") != 1 or spl.count(b"\0/mmc@ffa90000\0") < 1:
    sys.exit("the first stage does not look first where the chip started")
# The start command reads only that storage, and writes nothing. Linux gets the storage of the board (mmc 0) only if it started from there.
command = re.findall(rb"\0bootcmd=([^\0]*)", uboot["data"])
if len(command) != 1 or b"bootz" not in command[0]:
    sys.exit("start command: %r" % command)
if re.search(rb"write|erase|saveenv|fuse|otp", command[0]):
    sys.exit("the start command writes: %r" % command[0])
if set(re.findall(rb"load mmc (\S+)", command[0])) != {b"${devnum}:1"} or b"if test ${devnum} = 0; then fdt addr" not in command[0]:
    sys.exit("the start command uses other storage than the one it started from: %r" % command[0])
boot_screens.check(fit.nodes(tree["/images/fdt"]["data"]))
if b"GLUURPIC" not in uboot["data"]:
    sys.exit("no pictures in U-Boot")
print("first stage %d bytes, U-Boot %d bytes" % (len(spl), len(uboot["data"])))
