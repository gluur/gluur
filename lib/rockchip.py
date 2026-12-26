# SPDX-License-Identifier: GPL-3.0-only
"""The first stage for Rockchip's newer chips (header "RKNS", version 2)."""
import hashlib
import struct

BLOCK = 512
START = 64 * BLOCK  # where the boot ROM looks on a card


def first_stage(*programs):
    """A header of 2 KiB with the place, size and hash of each program, then the programs. The boot ROM runs them in this order:
    the one that sets up the memory, then the SPL. Equal to what U-Boot's `mkimage -T rksd` makes."""
    head = bytearray(4 * BLOCK)
    struct.pack_into("<4s4xII", head, 0, b"RKNS", 2 << 16 | 384, 1)
    at, body = 4, b""
    for number, part in enumerate(programs):
        part += bytes(-len(part) % 2048)
        blocks = len(part) // BLOCK
        head[120 + number * 88:120 + (number + 1) * 88] = struct.pack(
            "<IIII8x64s", blocks << 16 | at, 0xffffffff, 0, number + 1, hashlib.sha256(part).digest())
        at += blocks
        body += part
    head[1536:1568] = hashlib.sha256(head[:1536]).digest()
    return bytes(head) + body
