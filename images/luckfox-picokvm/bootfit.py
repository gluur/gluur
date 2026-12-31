# SPDX-License-Identifier: BSD-3-Clause
"""Checks what the boot chain of the RV1106 needs in boot.fit, a U-Boot image made from soc/rv1106/kernel/boot.its."""
import re

import fit

MAX_SIZE = 16 << 20
LOAD = 0x01000000    # where U-Boot puts the kernel, which then unpacks itself to 0x8000
MEMORY = 0x02008000  # where card/uenv.txt loads this file: the kernel must end before


def check(blob, board):
    """Returns the kernel release; raises fit.Error if the board would not start."""
    if len(blob) > MAX_SIZE:
        raise fit.Error("%d bytes, U-Boot has room for %d" % (len(blob), MAX_SIZE))
    tree = fit.nodes(blob)
    fit.verify(tree)
    trees = {}
    for storage in "mmc0", "mmc1":
        config = tree.get("/configurations/%s-%s" % (board, storage))
        if config is None:
            raise fit.Error("no configuration %s-%s" % (board, storage))
        images = {kind: "/images/" + config[kind].rstrip(b"\0").decode() for kind in ("kernel", "fdt")}
        for path in images.values():
            if not any(p.startswith(path + "/hash") for p in tree):
                raise fit.Error(path + " has no checksum")
        kernel, trees[storage] = tree[images["kernel"]], fit.nodes(tree[images["fdt"]]["data"])
    if any(int.from_bytes(kernel[key], "big") != LOAD for key in ("load", "entry")):
        raise fit.Error("the kernel is not for address %#x" % LOAD)
    if kernel["data"][36:40] != b"\x18\x28\x6f\x01" or LOAD + len(kernel["data"]) > MEMORY:
        raise fit.Error("the kernel is not a zImage for ARM that fits")
    # A system on a card must not see the eMMC, where the original system is.
    for storage, wanted in ("mmc0", True), ("mmc1", False):
        status = trees[storage].get("/mmc@ffa90000", {}).get("status", b"okay").rstrip(b"\0")
        if (status == b"okay") != wanted:
            raise fit.Error("the eMMC is %s in the device tree for %s" % ("off" if wanted else "on", storage))
    release = re.fullmatch(rb"Linux (\d\S+)\0", kernel.get("description", b""))
    if not release:
        raise fit.Error("no kernel release found")
    return release.group(1).decode()
