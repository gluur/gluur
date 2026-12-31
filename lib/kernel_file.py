# SPDX-License-Identifier: BSD-3-Clause
"""The packed kernel of the NanoKVM: a small loader, which soc/sg200x/loader has, and behind it Linux as "lz4 -l" packs it."""
import struct

MAGIC = b"GLUURLZ4"
HEAD = struct.Struct("<4Q")  # behind MAGIC at 8: where the packed kernel begins, its size, the size of the kernel, where it goes
LEGACY = 0x184c2102
BLOCK = 8 << 20


class Error(Exception):
    pass


def is_packed(data):
    return data[8:16] == MAGIC


def _block(data, pos, end, out):
    begin = len(out)
    while pos < end:
        token = data[pos]
        pos += 1
        n = token >> 4
        if n == 15:
            while True:
                n += data[pos]
                pos += 1
                if data[pos - 1] != 255:
                    break
        out += data[pos:pos + n]
        pos += n
        if pos == end:
            return
        back = data[pos] | data[pos + 1] << 8
        pos += 2
        n = token & 15
        if n == 15:
            while True:
                n += data[pos]
                pos += 1
                if data[pos - 1] != 255:
                    break
        n += 4
        at = len(out) - back
        if not back or at < begin:
            raise Error("damaged LZ4 data")
        if back >= n:
            out += out[at:at + n]
        else:
            out += (bytes(out[at:]) * (n // back + 1))[:n]
    raise Error("damaged LZ4 data")


def unpack(data):
    """The kernel. One that is not packed stays as it is."""
    if not is_packed(data):
        return data
    at, packed, size, _ = HEAD.unpack_from(data, 16)
    end = at + packed
    out = bytearray()
    try:
        if end != len(data) or struct.unpack_from("<I", data, at)[0] != LEGACY:
            raise Error("damaged LZ4 data")
        at += 4
        while at < end:
            n, = struct.unpack_from("<I", data, at)
            if at + 4 + n > end:
                raise Error("damaged LZ4 data")
            before = len(out)
            _block(data, at + 4, at + 4 + n, out)
            if len(out) - before > BLOCK:
                raise Error("damaged LZ4 data")
            at += 4 + n
    except (IndexError, struct.error):
        raise Error("damaged LZ4 data") from None
    if len(out) != size:
        raise Error("the kernel has %d bytes, the loader expects %d" % (len(out), size))
    return bytes(out)


def pack(loader, kernel, packed=None):
    """Puts a kernel behind the loader: the loader itself, or a packed kernel that begins with it. Without "packed", the output of
    "lz4 -l", the kernel is only stored. That is for tests, which need no small file."""
    if not is_packed(loader):
        raise Error("not our loader")
    at, _, _, to = HEAD.unpack_from(loader, 16)
    if packed is None:
        packed = struct.pack("<I", LEGACY)
        for begin in range(0, len(kernel), BLOCK):
            part = kernel[begin:begin + BLOCK]
            more = len(part) - 15
            head = b"\xf0" + b"\xff" * (more // 255) + bytes([more % 255]) if more >= 0 else bytes([len(part) << 4])
            packed += struct.pack("<I", len(head) + len(part)) + head + part
    out = loader[:16] + HEAD.pack(at, len(packed), len(kernel), to) + loader[16 + HEAD.size:at] + packed
    if unpack(out) != kernel:
        raise Error("the packed kernel is not the same")
    return out
