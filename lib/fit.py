# SPDX-License-Identifier: GPL-3.0-only
"""Reads images of U-Boot (FIT) and device trees, and checks the checksums in them."""
import hashlib
import struct
import zlib


class Error(Exception):
    pass


def nodes(blob):
    """Path of each node -> its properties."""
    if len(blob) < 40 or blob[:4] != b"\xd0\x0d\xfe\xed":
        raise Error("not a FIT image")
    total, structs, strings = struct.unpack(">3I", blob[4:16])
    if total > len(blob):
        raise Error("cut off: %d bytes, says %d" % (len(blob), total))
    pos, path, out = structs, [], {}
    while True:
        tag, = struct.unpack_from(">I", blob, pos)
        pos += 4
        if tag == 1:
            end = blob.index(b"\0", pos)
            path.append(blob[pos:end].decode())
            pos = (end + 4) & ~3
            out["/".join(path)] = {}
        elif tag == 2:
            path.pop()
        elif tag == 3:
            size, name = struct.unpack_from(">II", blob, pos)
            pos += 8
            key = blob[strings + name:blob.index(b"\0", strings + name)].decode()
            out["/".join(path)][key] = blob[pos:pos + size]
            pos = (pos + size + 3) & ~3
        elif tag == 9:
            return out
        elif tag != 4:
            raise Error("damaged structure")


def verify(tree):
    """Checks every checksum."""
    for path, node in tree.items():
        if "/hash" not in path:
            continue
        data = tree[path.rsplit("/", 1)[0]]["data"]
        algo = node["algo"].rstrip(b"\0").decode()
        if algo == "crc32":
            value = struct.pack(">I", zlib.crc32(data))
        else:
            value = hashlib.new(algo, data).digest()
        if value != node["value"]:
            raise Error("wrong checksum: " + path)
