# SPDX-License-Identifier: GPL-3.0-only
"""Reads boot.sd, a U-Boot FIT image, and checks what the boot chain needs."""
import gzip
import hashlib
import re
import struct
import zlib

CONFIG = "config-sg2002_licheervnano_sd"
LOAD = 0x80200000
BUFFER = 0x81800000  # where U-Boot loads boot.sd: the kernel must end before
MAX_SIZE = 16 << 20
ROOT = b"/dev/mmcblk0p2"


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


def cpio(data):
    """Name -> content of the files in a "newc" archive."""
    out, pos = {}, 0
    while data[pos:pos + 6] in (b"070701", b"070702"):
        field = [int(data[pos + 6 + 8 * i:pos + 14 + 8 * i], 16) for i in range(13)]
        name_end = pos + 110 + field[11]
        name = data[pos + 110:name_end - 1].decode()
        start = (name_end + 3) & ~3
        if name == "TRAILER!!!":
            break
        out[name.removeprefix("./")] = data[start:start + field[6]]
        pos = (start + field[6] + 3) & ~3
    return out


def check(blob):
    """Returns the kernel release; raises Error if the board would not start."""
    if len(blob) > MAX_SIZE:
        raise Error("%d bytes, U-Boot has room for %d" % (len(blob), MAX_SIZE))
    tree = nodes(blob)
    config = tree.get("/configurations/" + CONFIG)
    if config is None:
        raise Error("no configuration " + CONFIG)

    def image(kind):
        return tree["/images/" + config[kind].rstrip(b"\0").decode()]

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

    kernel = image("kernel")
    for key in "load", "entry":
        if int.from_bytes(kernel[key], "big") != LOAD:
            raise Error("kernel %s address is not %#x" % (key, LOAD))
    data = kernel["data"]
    if kernel["compression"].rstrip(b"\0") != b"none" or data[0x38:0x3c] != b"RSC\x05":
        raise Error("the kernel is not an uncompressed riscv Image")
    in_memory, = struct.unpack_from("<Q", data, 16)
    if LOAD + in_memory > BUFFER:
        raise Error("the kernel needs %d bytes and would overwrite boot.sd" % in_memory)
    release = re.search(rb"Linux version (\d\S+) \(", data)
    if not release:
        raise Error("no kernel release found")

    # The ramdisk mounts the root file system by a fixed name, whatever root= says.
    ramdisk = image("ramdisk")["data"]
    if ramdisk[:2] == b"\x1f\x8b":
        ramdisk = gzip.decompress(ramdisk)
    init = cpio(ramdisk).get("init", b"")
    if not re.search(rb"^mount .*" + ROOT + rb" /realroot$", init, re.M):
        raise Error("the ramdisk does not mount %s" % ROOT.decode())
    return release.group(1).decode()
