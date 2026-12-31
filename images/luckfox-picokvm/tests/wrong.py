# SPDX-License-Identifier: BSD-3-Clause
"""Wrong inputs that only this image can have, for tests/inputs.py, which also gives put, get and remove."""
import io
import os
import sys
import tarfile

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nanokvm", "tests"))
import common  # noqa: E402
import fit  # noqa: E402


def one_bit(folder):
    data = bytearray(get(folder, "boot.fit"))  # noqa: F821
    data[1 << 20] ^= 1
    put(folder, "boot.fit", bytes(data))  # noqa: F821


def tree(change):
    """Changes boot.fit, with checksums that are right"""
    def apply(folder):
        nodes = fit.nodes(get(folder, "boot.fit"))  # noqa: F821
        change(nodes)
        put(folder, "boot.fit", common.write_fit(nodes))  # noqa: F821
    return apply


def swap(nodes, board, which, other):
    nodes["/images/%s-%s" % (board, which)]["data"] = nodes["/images/%s-%s" % (board, other)]["data"]


def both(which, other):
    return tree(lambda nodes: [swap(nodes, board, which, other) for board in ("picokvm", "jetkvm")])


def release(nodes):
    nodes["/images/kernel"]["description"] = b"Linux 1.2.3\0"


def place(nodes):
    nodes["/images/kernel"]["load"] = (0x8000).to_bytes(4, "big")


def old_archive(folder):
    name, = (f for f in os.listdir(folder) if f.startswith("gluur-alpine-"))
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo("etc"))
    put(folder, name, out.getvalue())  # noqa: F821


WRONG = [
    ("boot.fit", one_bit),
    ("the eMMC is on in the device tree for mmc1", both("card", "emmc")),
    ("the eMMC is off in the device tree for mmc0", both("emmc", "card")),
    ("boot.fit has kernel 1.2.3", tree(release)),
    ("the kernel is not for address", tree(place)),
    ("the Alpine archive is too old", old_archive),
]
