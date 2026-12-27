# SPDX-License-Identifier: GPL-3.0-only
"""Makes a read-only squashfs file system from a list of files, and reads one.

The same files give the same bytes, with the same version of liblzma. The form is that of version 4.0, see
Documentation/filesystems/squashfs.rst of Linux. All files belong to root, and there are no hard links and extended attributes.
"""
import concurrent.futures
import lzma
import os
import stat
import struct

MAGIC, NONE = 0x73717368, 0xffffffffffffffff
XZ = 4
META = 8192             # bytes of a block of metadata
STORED = 1 << 24        # a block that was not compressed
BLOCK = 128 << 10
DIR, FILE, LINK, LONG_DIR = 1, 2, 3, 8


def xz(data, size):
    """For the small decoder in the kernel: CRC-32, and never more memory than a block"""
    return lzma.compress(data, lzma.FORMAT_XZ, lzma.CHECK_CRC32, None, [{"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME, "dict_size": size}])


class Meta:
    """Metadata: blocks of 8 KB, each compressed. A place in it is the start of a block and the offset in it."""

    def __init__(self, pack):
        self.pack, self.out, self.rest = pack, bytearray(), bytearray()

    def place(self):
        return len(self.out), len(self.rest)

    def add(self, data):
        self.rest += data
        while len(self.rest) >= META:
            self._block(self.rest[:META])
            del self.rest[:META]

    def _block(self, data):
        small = self.pack(bytes(data), META)
        self.out += struct.pack("<H", len(small)) + small if len(small) < len(data) else struct.pack("<H", len(data) | 0x8000) + data

    def end(self):
        if self.rest:
            self._block(self.rest)
            self.rest = bytearray()
        return bytes(self.out)


def make(entries, time, block=BLOCK, pack=xz, kind=XZ, options=b""):
    """entries: path -> (mode with type, content or link target). Returns the file system, a multiple of 4 KB."""
    out = bytearray(96) + options
    regular = [p for p in sorted(entries) if stat.S_ISREG(entries[p][0])]
    # Small files, and the ends of larger ones that would waste space, share blocks ("fragments").
    whole, ends, shared, placed = {}, {}, [bytearray()], {}
    for path in regular:
        data = entries[path][1]
        if data in placed:
            continue
        placed[data] = path
        rest = len(data) % block if len(data) < 16 * block else 0
        cut = len(data) - rest
        whole[path] = [data[at:at + block] for at in range(0, cut, block)]
        if rest:
            if len(shared[-1]) + rest > block:
                shared.append(bytearray())
            ends[path] = len(shared) - 1, len(shared[-1])
            shared[-1] += data[cut:]
    if not shared[-1]:
        shared.pop()

    def press(data):
        if data.count(0) == len(data):
            return b"", 0  # a hole
        small = pack(bytes(data), block)
        return (small, len(small)) if len(small) < len(data) else (bytes(data), len(data) | STORED)
    # Four at the same time: the build is much faster, and the machine can still do something else.
    with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        waiting = {path: [pool.submit(press, part) for part in parts] for path, parts in whole.items()}
        last = [pool.submit(press, part) for part in shared]
        where = {}
        for path in whole:
            start, sizes = len(out), []
            for one in waiting.pop(path):
                data, size = one.result()
                out += data
                sizes.append(size)
            where[path] = start, sizes
        fragments = Meta(pack)
        for one in last:
            data, size = one.result()
            if not data:
                data, size = bytes(block), block | STORED
            fragments.add(struct.pack("<QII", len(out), size, 0))
            out += data

    inodes, folders = Meta(pack), Meta(pack)
    children = {"/": []}
    for path in sorted(entries):
        if stat.S_ISDIR(entries[path][0]):
            children.setdefault(path, [])
    for path in entries:
        children[os.path.dirname(path)].append(path)
    # Contents come before their folder, because the folder says where they are.
    order = []

    def visit(folder):
        for path in sorted(children[folder], key=lambda p: os.path.basename(p).encode()):
            if path in children:
                visit(path)
            else:
                order.append(path)
        order.append(folder)
    visit("/")
    number = {path: n for n, path in enumerate(order, 1)}
    place = {}

    def head(what, path):
        mode = entries[path][0] if path in entries else 0o755
        return struct.pack("<HHHHII", what, mode & 0o7777, 0, 0, time, number[path])

    for path in order:
        if path not in children:
            mode, content = entries[path]
            here = inodes.place()
            if stat.S_ISLNK(mode):
                place[path] = here, LINK
                inodes.add(head(LINK, path) + struct.pack("<II", 1, len(content)) + content)
            else:
                first = placed[content]
                start, sizes = where[first]
                part, offset = ends.get(first, (0xffffffff, 0))
                place[path] = here, FILE
                inodes.add(head(FILE, path) + struct.pack("<IIII", start, part, offset, len(content)) + struct.pack("<%dI" % len(sizes), *sizes))
            continue
        start, size = folders.place(), 3
        names = sorted(children[path], key=lambda p: os.path.basename(p).encode())
        while names:
            # One header for at most 256 names whose inodes are in one block of metadata
            block_of, base = place[names[0]][0][0], number[names[0]]
            group = []
            while names and len(group) < 256 and place[names[0]][0][0] == block_of and abs(number[names[0]] - base) < 32768:
                group.append(names.pop(0))
            data = struct.pack("<III", len(group) - 1, block_of, base)
            for p in group:
                name = os.path.basename(p).encode()
                data += struct.pack("<HhHH", place[p][0][1], number[p] - base, place[p][1], len(name) - 1) + name
            folders.add(data)
            size += len(data)
        links = 2 + sum(p in children for p in children[path])
        parent = number[os.path.dirname(path)] if path != "/" else len(order) + 1
        here = inodes.place()
        place[path] = here, DIR
        if size < 65536:
            inodes.add(head(DIR, path) + struct.pack("<IIHHI", start[0], links, size, start[1], parent))
        else:
            inodes.add(head(LONG_DIR, path) + struct.pack("<IIIIHHI", links, size, start[0], parent, 0, start[1], 0xffffffff))

    root = place["/"][0]
    table = {"inodes": len(out)}
    out += inodes.end()
    table["folders"] = len(out)
    out += folders.end()
    owner = Meta(pack)
    owner.add(struct.pack("<I", 0))
    for name, meta, count in ("fragments", fragments, len(shared)), ("owners", owner, 0):
        # Where each block of this table is: 512 fragments fill one
        base = len(out)
        meta_blocks = meta.end()
        starts, at = [], 0
        while at < len(meta_blocks):
            starts.append(base + at)
            at += 2 + (struct.unpack_from("<H", meta_blocks, at)[0] & 0x7fff)
        out += meta_blocks
        table[name] = len(out)
        out += struct.pack("<%dQ" % len(starts), *starts)
    used = len(out)
    flags = 0x200 | (0x10 if not shared else 0) | (0x400 if options else 0)
    out[:96] = struct.pack("<IIIIIHHHHHHQQQQQQQQ", MAGIC, len(order), time, block, len(shared), kind, block.bit_length() - 1, flags, 1, 4, 0,
                           root[0] << 16 | root[1], used, table["owners"], NONE, table["inodes"], table["folders"],
                           table["fragments"], NONE)
    out += bytes(-len(out) % 4096)
    return bytes(out)


def size(head):
    """How many bytes the file system has, from its first 96. None if it is none."""
    return struct.unpack_from("<Q", head, 40)[0] + 4095 & ~4095 if len(head) >= 96 and head[:4] == struct.pack("<I", MAGIC) else None


def read(data):
    """path -> (mode with type, content or link target), of a file system with XZ"""
    fields = struct.unpack_from("<IIIIIHHHHHHQQQQQQQQ", data)
    if fields[0] != MAGIC or fields[5] != XZ or fields[9] != 4:
        raise ValueError("no squashfs file system with XZ")
    block, fragment_count, root = fields[3], fields[4], fields[11]
    inode_table, folder_table, fragment_table = fields[15], fields[16], fields[17]
    cache = {}

    def plain(at, size):
        if not size:
            return None
        raw = data[at:at + (size & STORED - 1)]
        return raw if size & STORED else lzma.decompress(raw)

    def meta(at):
        if at not in cache:
            head, = struct.unpack_from("<H", data, at)
            raw = data[at + 2:at + 2 + (head & 0x7fff)]
            cache[at] = raw if head & 0x8000 else lzma.decompress(raw), at + 2 + (head & 0x7fff)
        return cache[at]

    class Stream:
        def __init__(self, table, start, offset):
            self.at, self.offset = table + start, offset

        def take(self, count):
            got = b""
            while len(got) < count:
                content, after = meta(self.at)
                part = content[self.offset:self.offset + count - len(got)]
                got, self.offset = got + part, self.offset + len(part)
                if self.offset >= len(content):
                    self.at, self.offset = after, 0
            return got

        def unpack(self, form):
            return struct.unpack(form, self.take(struct.calcsize(form)))
    pieces = []
    for n in range(fragment_count):
        at, = struct.unpack_from("<Q", data, fragment_table + n // 512 * 8)
        pieces.append(struct.unpack_from("<QI", meta(at)[0], n % 512 * 16))
    ends, out = {}, {}

    def inode(path, start, offset):
        s = Stream(inode_table, start, offset)
        what, mode, _, _, _, _ = s.unpack("<HHHHII")
        if what in (DIR, LONG_DIR):
            if what == DIR:
                begin, _, size, inside, _ = s.unpack("<IIHHI")
            else:
                _, size, begin, _, _, inside, _ = s.unpack("<IIIIHHI")
            out[path or "/"] = stat.S_IFDIR | mode, b""
            names, left = Stream(folder_table, begin, inside), size - 3
            while left > 0:
                count, base, _ = names.unpack("<III")
                left -= 12
                for _ in range(count + 1):
                    at, _, _, length = names.unpack("<HhHH")
                    name = names.take(length + 1).decode()
                    left -= 8 + length + 1
                    inode(path + "/" + name, base, at)
        elif what == LINK:
            _, length = s.unpack("<II")
            out[path] = stat.S_IFLNK | mode, s.take(length)
        elif what == FILE:
            begin, part, inside, size = s.unpack("<IIII")
            count = size // block if part != 0xffffffff else (size + block - 1) // block
            content = bytearray()
            for one in s.unpack("<%dI" % count):
                content += plain(begin, one) or bytes(min(block, size - len(content)))
                begin += one & STORED - 1
            if part != 0xffffffff:
                if part not in ends:
                    ends[part] = plain(*pieces[part])
                content += ends[part][inside:inside + size - len(content)]
            if len(content) != size:
                raise ValueError("damaged: " + path)
            out[path] = stat.S_IFREG | mode, bytes(content)
        else:
            raise ValueError("unexpected kind of file: " + path)
    inode("", root >> 16, root & 0xffff)
    return out
