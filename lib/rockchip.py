# SPDX-License-Identifier: BSD-3-Clause
"""Build the first stage for Rockchip chips: an "RKNS" header, then the memory setup and the SPL."""

import hashlib
import struct

START = 32768  # place of the header on the card, in bytes
TREE = b"\xd0\x0d\xfe\xed"  # how a U-Boot image and a device tree begin

SECTOR = 512
BLOCK = 2048  # the header and each padded program fill whole blocks
LARGEST_FIELD = 0xFFFF  # position and size of a program have 16 bits each, in sectors

PROGRAM_COUNT = 2
HASH_IS_SHA256 = 1
NO_ADDRESS = 0xFFFFFFFF

FIRST_ENTRY = 120
HEADER_HASH = 1536  # the hash covers everything in front of it

# All numbers are little-endian; "x" is an unused zero byte.
HEADER_FIELDS = struct.Struct("<4s4xHHI")  # mark, hashed size in units of 4 bytes, number of programs, kind of hash
ENTRY = struct.Struct("<HHIII8x32s32x")  # first sector, sectors, address, flags, program number, hash


def first_stage(*programs):
    """Return the header and both programs, given in the order in which they run, as one bytes object."""
    if len(programs) != PROGRAM_COUNT:
        raise ValueError(f"the first stage needs {PROGRAM_COUNT} programs, not {len(programs)}")

    header = bytearray(BLOCK)
    HEADER_FIELDS.pack_into(header, 0, b"RKNS", HEADER_HASH // 4, PROGRAM_COUNT, HASH_IS_SHA256)

    padded_programs = []
    first_sector = BLOCK // SECTOR  # counted from the start of the header, not of the card
    for number, program in enumerate(programs, start=1):
        if not program:
            raise ValueError(f"program {number} is empty")
        padded = program + bytes(-len(program) % BLOCK)
        sectors = len(padded) // SECTOR
        if sectors > LARGEST_FIELD:
            raise ValueError(f"program {number} is too large: {sectors} sectors, at most {LARGEST_FIELD} fit in the header")
        if first_sector > LARGEST_FIELD:
            raise ValueError(f"program {number - 1} is too large: program {number} would begin at sector {first_sector}, "
                             f"at most {LARGEST_FIELD} fits in the header")
        position = FIRST_ENTRY + (number - 1) * ENTRY.size
        ENTRY.pack_into(header, position, first_sector, sectors, NO_ADDRESS, 0, number, hashlib.sha256(padded).digest())
        padded_programs.append(padded)
        first_sector += sectors

    header_hash = hashlib.sha256(header[:HEADER_HASH]).digest()
    header[HEADER_HASH:HEADER_HASH + len(header_hash)] = header_hash
    return bytes(header) + b"".join(padded_programs)
