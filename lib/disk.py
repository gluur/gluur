# SPDX-License-Identifier: GPL-3.0-only
"""Writes the image: the partition table and all parts of the definition."""
import hashlib
import os
import struct

import fat16
import squashfs
from checks import fail
from define import MB, SECTOR, Empty, Extended, Fat, Raw, Squash

STEP = 4096  # between the tables of logical partitions


def chs(sector):
    head, rest = sector // 63 % 255, sector % 63
    cylinder = min(sector // (63 * 255), 1023)
    return bytes((head, rest + 1 | cylinder >> 2 & 0xc0, cylinder & 0xff))


def entry(active, kind, start, count, base=0):
    return struct.pack("<B3sB3sII", 0x80 if active else 0, chs(start), kind, chs(start + count - 1), start - base, count)


def table(parts, identity):
    out = bytearray(SECTOR)
    out[440:444] = identity[16:20]
    for p in parts:
        if 0 < p.number < 5:
            at = 446 + 16 * (p.number - 1)
            out[at:at + 16] = entry(p.active, p.kind, p.start // SECTOR, p.size // SECTOR)
    out[510:] = b"\x55\xaa"
    return bytes(out)


def logical_tables(extended, parts):
    """The first bytes of an extended partition: one table for each partition from 5, with the way to the next one"""
    out, first = bytearray(extended.tables), extended.start // SECTOR
    parts = sorted((p for p in parts if p.number > 4), key=lambda p: p.number)
    for n, p in enumerate(parts):
        at = n * STEP
        here = first + at // SECTOR
        out[at + 446:at + 462] = entry(False, p.kind, p.start // SECTOR, p.size // SECTOR, here)
        if n + 1 < len(parts):
            after, there = parts[n + 1], here + STEP // SECTOR
            out[at + 462:at + 478] = entry(False, 5, there, (after.start + after.size) // SECTOR - there, first)
        out[at + 510:at + 512] = b"\x55\xaa"
    return bytes(out)


def squash(part, system):
    """The bytes of a Squash"""
    data = squashfs.make(system, system.time)
    if len(data) > part.size:
        fail("the system has %d MB, there is room for %d" % (len(data) >> 20, part.size >> 20))
    return data


def write(output, parts, contents, system, identity):
    """contents: name of a part -> bytes (Raw) or list of (name, content) (Fat). Returns the checksum, and what a part can say about
    its size: name -> free bytes of a Fat or Squash."""
    parts = sorted(parts, key=lambda p: p.start)
    ready, free = {}, {}
    for p in parts:
        if isinstance(p, Raw):
            ready[p.name] = contents.get(p.name) or fail("nothing for %s" % p.name)
            if len(ready[p.name]) > p.size:
                fail("%s has %d bytes, there is room for %d" % (p.name, len(ready[p.name]), p.size))
        elif isinstance(p, Extended):
            ready[p.name] = logical_tables(p, parts)
        elif isinstance(p, Empty):
            ready[p.name] = bytes(p.cleared)
        elif isinstance(p, Squash):
            ready[p.name] = contents[p.name] = squash(p, system)
            free[p.name] = p.size - len(ready[p.name])
        elif isinstance(p, Fat):
            try:
                ready[p.name], free[p.name] = fat16.make(p.size // SECTOR, p.label, contents.get(p.name, []), p.serial)
            except ValueError as e:
                fail(str(e))
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    unfinished = output + ".part"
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
                if ready.get(p.name) == b"":
                    continue
                while gap := min(p.start - out.tell(), MB):
                    put(bytes(gap))
                put(ready[p.name])
            out.truncate(out.tell())
        os.replace(unfinished, output)
    finally:
        if os.path.exists(unfinished):
            os.remove(unfinished)
    return total.hexdigest(), free
