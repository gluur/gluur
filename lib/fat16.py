# SPDX-License-Identifier: BSD-3-Clause
"""Writes a FAT16 file system like the one on the stock card.

The boot ROM of the chip is closed and has to find fip.bin in it. So this keeps
to the stock card's values (clusters of 2 KB, 4 reserved sectors, 512 entries,
lower case marked the way Linux and mtools do it), and puts fip.bin first and in
one piece. Only the size differs.
"""
import struct

SECTOR = 512
PER_CLUSTER = 4
RESERVED = 4
ENTRIES = 512
CLUSTER = SECTOR * PER_CLUSTER
DATE = (2026 - 1980) << 9 | 1 << 5 | 1  # fixed, for equal images


def _short(name):
    """(11 bytes, case flags) if the name needs no long entry, else None."""
    base, dot, ext = name.partition(".")
    legal = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-~!#$%&@")
    if not 1 <= len(base) <= 8 or len(ext) > 3 or "." in ext or (dot and not ext) or set(base + ext) - legal:
        return None
    flags = 0
    for part, flag in (base, 8), (ext, 16):
        if part != part.upper():
            if part != part.lower():
                return None
            flags |= flag
    return (base.upper().ljust(8) + ext.upper().ljust(3)).encode(), flags


def _long(name, number):
    """Long entries and the 11 bytes of the made-up short name."""
    base, _, ext = name.rpartition(".") if "." in name[1:] else (name, "", "")
    keep = "".join(c for c in base.upper() if c.isalnum() or c == "_")
    short = ("%s~%d" % (keep[:6], number)).ljust(8) + ext.upper()[:3].ljust(3)
    short = short.encode()
    total = 0
    for c in short:
        total = ((total & 1) << 7 | total >> 1) + c & 0xff
    text = name.encode("utf-16-le") + b"\0\0"
    text += b"\xff" * (-len(text) % 26) if len(name) % 13 else b""
    if len(name) % 13 == 0:
        text = name.encode("utf-16-le")
    parts = [text[i:i + 26] for i in range(0, len(text), 26)]
    out = b""
    for i in range(len(parts), 0, -1):
        p = parts[i - 1]
        order = i | (0x40 if i == len(parts) else 0)
        out += struct.pack("<B10sBBB12sH4s", order, p[:10], 15, 0, total, p[10:22], 0, p[22:26])
    return out, short


def _entry(name, number, kind, first, length):
    """All entries of one file or folder"""
    if not name or len(name) > 255 or set(name) & set('/\\:*?"<>|') or min(name) < " " or name[-1] in ". ":
        raise ValueError("no name for a file: %r" % name)
    short, extra, flags = _short(name), b"", 0
    if short:
        short, flags = short
    else:
        extra, short = _long(name, number)
    return extra + short + struct.pack("<BBBHHHHHHHI", kind, flags, 0, 0, DATE, DATE, 0, 0, DATE, first, length)


def make(sectors, label, files, serial=0x474c5552):
    """files: list of (path, content), in this order. A path can have one folder, "folder/name"."""
    if sectors > 0xffff:
        raise ValueError("larger than the 16-bit size that the stock card uses")
    fat_sectors = 1
    while True:
        clusters = (sectors - RESERVED - 2 * fat_sectors - ENTRIES * 32 // SECTOR) // PER_CLUSTER
        if (clusters + 2) * 2 <= fat_sectors * SECTOR:
            break
        fat_sectors += 1
    assert 4085 <= clusters < 65525

    boot = struct.pack("<3s8sHBHBHHBHHHII", b"\xeb\x3c\x90", b"mkfs.fat", SECTOR, PER_CLUSTER, RESERVED, 2,
                       ENTRIES, sectors, 0xf8, fat_sectors, 32, 2, 0, 0)
    boot += struct.pack("<BBBI11s8s", 0x80, 0, 0x29, serial, label.ljust(11).encode(), b"FAT16   ")
    boot = boot.ljust(510, b"\0") + b"\x55\xaa"

    fat = [0xfff8, 0xffff]
    root = label.ljust(11).encode() + struct.pack("<BBBHHHHHHHI", 8, 0, 0, 0, DATE, DATE, 0, 0, DATE, 0, 0)
    data = b""

    def store(content):
        nonlocal data
        if not content:
            return 0
        first, count = len(fat), -(-len(content) // CLUSTER)
        fat.extend(range(first + 1, first + count))
        fat.append(0xffff)
        data += content.ljust(count * CLUSTER, b"\0")
        return first

    folders = {}
    for number, (path, content) in enumerate(files, 1):
        folder, slash, name = path.rpartition("/")
        entry = _entry(name, number, 0x20, store(content), len(content))
        if slash:
            folders.setdefault(folder, []).append(entry)
        else:
            root += entry
    # One after the other, so that the files are where they were without folders.
    for number, (folder, entries) in enumerate(folders.items(), len(files) + 1):
        first = len(fat)
        dots = b"".join(n.ljust(11) + struct.pack("<BBBHHHHHHHI", 0x10, 0, 0, 0, DATE, DATE, 0, 0, DATE, at, 0)
                        for n, at in ((b".", first), (b"..", 0)))
        root += _entry(folder, number, 0x10, store(dots + b"".join(entries)), 0)
    if len(fat) > clusters + 2:
        raise ValueError("the partition '%s' is too small by %d KB" % (label, (len(fat) - clusters - 2) * 2))
    if len(root) > ENTRIES * 32:
        raise ValueError("too many files")
    table = struct.pack("<%dH" % len(fat), *fat).ljust(fat_sectors * SECTOR, b"\0")
    out = boot.ljust(RESERVED * SECTOR, b"\0") + table * 2 + root.ljust(ENTRIES * 32, b"\0") + data
    return out.ljust(sectors * SECTOR, b"\0"), (clusters + 2 - len(fat)) * CLUSTER


def read(data):
    """Path -> content of the files in a FAT16 file system, also in folders. Short names are in lower case."""
    reserved, copies, entries = struct.unpack_from("<HBH", data, 14)
    size, cluster_size = struct.unpack_from("<H", data, 22)[0], data[13] * SECTOR
    table = struct.unpack_from("<%dH" % (size * SECTOR // 2), data, reserved * SECTOR)
    top = (reserved + copies * size) * SECTOR
    first, out = top + entries * 32, {}

    def chain(cluster):
        found = b""
        while 2 <= cluster < 0xfff0:
            found += data[first + (cluster - 2) * cluster_size:][:cluster_size]
            cluster = table[cluster]
        return found

    def folder(content, path):
        long = b""
        for at in range(0, len(content), 32):
            e = content[at:at + 32]
            if not e[0]:
                break
            if e[11] == 0x0f and e[0] != 0xe5:
                long = e[1:11] + e[14:26] + e[28:32] + long  # a piece of a long name, the last one first
                continue
            name, long = path + (long.decode("utf-16-le").split("\0")[0] or
                                 (e[:8].decode("latin-1").strip() + "." + e[8:11].decode("latin-1").strip()).strip(".").lower()), b""
            if e[0] in (0xe5, 0x2e) or e[11] & 8:
                continue
            cluster, length = struct.unpack_from("<HI", e, 26)
            if e[11] & 16:
                folder(chain(cluster), name + "/")
            else:
                out[name] = chain(cluster)[:length]
    folder(data[top:first], "")
    return out
