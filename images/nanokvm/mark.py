# SPDX-License-Identifier: BSD-3-Clause
"""The mark that says which of the two systems starts: two copies of 512 bytes, each in the form of a U-Boot environment.

    bytes 0 to 3    CRC-32 of bytes 4 to 511, the usual one of zlib, little-endian
    from byte 4     "gluur_mark=1", "gluur_n=0x1c", "gluur_keep=a", "gluur_once=no", each with a zero byte at its end; then zeros

n is a number from 1 up, in hexadecimal with 0x. The copy with the higher n counts; with the same n, the first copy. keep is a or b.
once is yes if the other system is to start once, and usb if the SD card is to be a USB drive once. U-Boot adds "gluur_tried=yes" when it
starts the other system once: it stays until the mark is written again, and says that this system did not stay. The order of the lines means nothing, and lines with other names are ignored.
"""
import re
import struct
import zlib

SIZE = 512
FIRST, SECOND = 0x18000, 0x18400  # sectors
SCREEN = 0x18600  # the name of the display, in the same form. Linux writes it once, U-Boot only reads it


def pack(n, keep, once):
    """once is True, False or 'usb'"""
    data = b"gluur_mark=1\0gluur_n=%#x\0gluur_keep=%s\0gluur_once=%s\0" % (n, keep.encode(), b"usb" if once == "usb" else b"yes" if once else b"no")
    data = data.ljust(SIZE - 4, b"\0")
    return struct.pack("<I", zlib.crc32(data)) + data


def pack_screen(name):
    """The block for SCREEN: cube or pcie. Without it, U-Boot touches no pin of a display."""
    if name not in ("cube", "pcie"):
        raise ValueError(name)
    data = (b"gluur_screen=%s\0" % name.encode()).ljust(SIZE - 4, b"\0")
    return struct.pack("<I", zlib.crc32(data)) + data


def unpack(block):
    """(n, keep, once), or None if this copy does not count"""
    crc, = struct.unpack_from("<I", block)
    if len(block) != SIZE or zlib.crc32(block[4:]) != crc:
        return None
    lines = dict(line.split(b"=", 1) for line in block[4:].split(b"\0\0")[0].split(b"\0") if b"=" in line)
    number = re.fullmatch(rb"0x([0-9a-f]{1,8})", lines.get(b"gluur_n", b""))
    if lines.get(b"gluur_mark") != b"1" or not number or not 0 < int(number.group(1), 16) or lines.get(b"gluur_keep") not in (b"a", b"b"):
        return None
    return int(number.group(1), 16), lines[b"gluur_keep"].decode(), lines.get(b"gluur_once") == b"yes"
