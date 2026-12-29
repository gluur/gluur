#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Is the image for the NanoKVM Lite the one for the Cube and PCIe, with the mark, no display for the boot loader and other names, and nothing else?

    images/nanokvm-lite/tests/same.py CUBE LITE     (two images from the same inputs and the same version)
"""
import os
import sys

sys.dont_write_bytecode = True
TOP = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
sys.path[:0] = [os.path.join(TOP, "lib"), os.path.join(TOP, "images", "nanokvm", "tests")]
import common  # noqa: E402
import define  # noqa: E402
import fat16  # noqa: E402
from define import Empty, Extended, Fat, Raw, Squash  # noqa: E402

NAMES = {"/etc/gluur-image", "/usr/share/gluur/manifest.txt"}  # the number of the image, and its board


def fail(text):
    sys.exit("FAIL: " + text)


def part(path, p):
    with open(path, "rb") as f:
        f.seek(p.start)
        return f.read(p.size)


def text(data):
    """The manifest without the line with the boards"""
    return [line for line in data.decode().splitlines() if not line.startswith("for: ")]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    cube, lite = sys.argv[1:]
    a, b = common.system(cube), common.system(lite)
    differ = {p for p in set(a) | set(b) if a.get(p) != b.get(p)}
    if differ != NAMES | {"/etc/gluur-board"} or "/etc/gluur-board" in a or b["/etc/gluur-board"][1] != b"nanokvm-lite\n":
        fail("files of the system: %s" % sorted(differ ^ (NAMES | {"/etc/gluur-board"})))
    if text(a["/usr/share/gluur/manifest.txt"][1]) != text(b["/usr/share/gluur/manifest.txt"][1]):
        fail("the manifests differ in more than the boards; are both made from the same inputs?")
    for p in define.load("nanokvm").IMAGE.disk:
        if isinstance(p, (Squash, Extended)):
            continue
        one, two = part(cube, p), part(lite, p)
        if isinstance(p, Fat):
            one, two = fat16.read(one), fat16.read(two)
            if list(one) != list(two) or {n for n in one if one[n] != two[n]} != ({"ver", "manifest.txt", "uEnv.txt"} if p.name == "boot" else set()):
                fail("files of the partition " + p.name)
            if p.name == "boot" and one["uEnv.txt"].replace(b"\ngluur_screen=auto\n", b"\ngluur_screen=none\n") != two["uEnv.txt"]:
                fail("uEnv.txt differs in more than the display")
        elif isinstance(p, (Raw, Empty)) and one != two:
            fail("the part " + p.name)
    print("ok: %d files of the system are the same; the image for the Lite has the mark, a number of its own and its name" % len(set(a) & set(b) - NAMES))


if __name__ == "__main__":
    main()
