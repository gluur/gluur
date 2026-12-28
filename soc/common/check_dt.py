# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, The Gluur authors
"""Check that every enabled node of a device tree has a driver.

Usage: check_dt.py TREE.dtb BUILD-DIRECTORY [MODULE.ko...]

A driver counts when one of the node's names stands in the kernel or in a
module as a whole string. That finds names that nobody handles; it does not
prove that the driver works.
"""

import pathlib
import struct
import sys

# Handled without a driver, or only a description of the board.
NO_DRIVER = {
    "/": "the board",
    "/cpus/cpu@0/interrupt-controller": "set up with the processor",
    "/soc": "a bus",
}
# The same, by what the node is.
NO_DRIVER_NAMES = {
    b"snps,dw-apb-gpio-port": "part of the GPIO block above it",
    b"arm,cortex-a53": "the processor",
    b"arm,cortex-a7": "the processor",
    b"thead,c906": "the processor",
    b"rockchip,drm-logo": "memory that the boot loader used for a picture",
    b"arm,cortex-a7-pmu": "counters for perf, which is not built",
    b"rockchip,rv1106-saradc": "Linux has no driver for it, and nothing uses it",
    b"syscon-reboot-mode": "not built: no board of ours restarts into a loader",
    b"thead,c900-clint": "OpenSBI uses it, Linux asks OpenSBI for the time",
}


def nodes(blob):
    magic, _, at_struct, at_strings = struct.unpack_from(">4I", blob)
    if magic != 0xD00DFEED:
        sys.exit("not a device tree")
    at, path, found = at_struct, [], {}
    while True:
        (token,) = struct.unpack_from(">I", blob, at)
        at += 4
        if token == 1:  # begin
            end = blob.index(b"\0", at)
            path.append(blob[at:end].decode())
            at = end + 1 + 3 & ~3
            found["/".join(path) or "/"] = {}
        elif token == 2:  # end
            path.pop()
        elif token == 3:  # property
            size, name = struct.unpack_from(">2I", blob, at)
            at += 8
            name = blob[at_strings + name:blob.index(b"\0", at_strings + name)]
            found["/".join(path) or "/"][name.decode()] = blob[at:at + size]
            at = at + size + 3 & ~3
        elif token == 9:
            return found


def main():
    tree = nodes(pathlib.Path(sys.argv[1]).read_bytes())
    build = pathlib.Path(sys.argv[2])
    binaries = {"kernel": (build / "vmlinux").read_bytes()}
    for path in [*sorted(build.rglob("*.ko")), *map(pathlib.Path, sys.argv[3:])]:
        binaries[path.name] = path.read_bytes()
    bad = count = 0
    for path, properties in tree.items():
        parts = path.split("/")
        parents = ["/".join(parts[:i]) or "/" for i in range(1, len(parts) + 1)]
        if any(tree[p].get("status", b"okay\0") not in (b"okay\0", b"ok\0")
               for p in parents):
            continue
        names = [n for n in properties.get("compatible", b"").split(b"\0") if n]
        if not names or path in NO_DRIVER or NO_DRIVER_NAMES.keys() & set(names):
            continue
        count += 1
        by = [file for file, data in binaries.items()
              if any(b"\0" + n + b"\0" in data for n in names)]
        if by:
            print(f"  {path}: {by[0]}")
        else:
            print(f"  {path}: NO DRIVER for {b', '.join(names).decode()}")
            bad += 1
    print(f"{count} enabled nodes, {bad} without a driver")
    sys.exit(bad != 0)


main()
