# SPDX-License-Identifier: GPL-3.0-only
"""Writes the image: the partition table and all parts of the definition."""
import hashlib
import os
import struct
import uuid

import ext4
import fat16
from checks import fail
from define import MB, SECTOR, Ext4, Fat, Raw


def chs(sector):
    head, rest = sector // 63 % 255, sector % 63
    cylinder = min(sector // (63 * 255), 1023)
    return bytes((head, rest + 1 | cylinder >> 2 & 0xc0, cylinder & 0xff))


def table(parts, identity):
    out = bytearray(SECTOR)
    out[440:444] = identity[16:20]
    for p in parts:
        if not isinstance(p, Raw):
            start, count = p.start // SECTOR, p.size // SECTOR
            at = 446 + 16 * (p.number - 1)
            out[at:at + 16] = struct.pack("<B3sB3sII", 0x80 if p.active else 0, chs(start), p.kind, chs(start + count - 1), start, count)
    out[510:] = b"\x55\xaa"
    return bytes(out)


def write(output, parts, contents, system, identity):
    """contents: name of a part -> bytes (Raw) or list of (name, content) (Fat). Returns the checksum and the free bytes of each Fat."""
    parts = sorted(parts, key=lambda p: p.start)
    ready, free = {}, {}
    for p in parts:
        if isinstance(p, Raw):
            ready[p.name] = contents.get(p.name) or fail("nothing for %s" % p.name)
            if len(ready[p.name]) > p.size:
                fail("%s has %d bytes, there is room for %d" % (p.name, len(ready[p.name]), p.size))
        elif isinstance(p, Fat):
            try:
                ready[p.name], free[p.name] = fat16.make(p.size // SECTOR, p.label, contents.get(p.name, []), p.serial)
            except ValueError as e:
                fail(str(e))
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    unfinished, file_system = output + ".part", output + ".ext4"
    total = hashlib.sha256()
    try:
        with open(unfinished, "wb") as out:
            def put(data):
                total.update(data)
                if data.count(0) == len(data):
                    out.seek(len(data), os.SEEK_CUR)  # a hole
                else:
                    out.write(data)
            put(table(parts, identity))
            for p in parts:
                while gap := min(p.start - out.tell(), MB):
                    put(bytes(gap))
                if isinstance(p, Ext4):
                    ext4.make(file_system, p.filled, p.label, str(uuid.UUID(bytes=identity[:16], version=4)), system.time, system)
                    with open(file_system, "rb") as f:
                        while chunk := f.read(MB):
                            put(chunk)
                else:
                    put(ready[p.name])
            out.truncate(out.tell())
        os.replace(unfinished, output)
    finally:
        for path in unfinished, file_system, file_system + ".conf":
            if os.path.exists(path):
                os.remove(path)
    return total.hexdigest(), free
