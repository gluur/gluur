#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Parse and check a Sophgo CV181x/SG200x fip.bin.

Usage: fipinfo.py [--json] [--extract DIR] fip.bin

Independent of the vendor's fiptool.py: it reads the layout, verifies every
checksum and checks that all parts lie inside the file without overlap.
Exit status is 0 only when all checks pass.
"""
import argparse
import binascii
import hashlib
import json
import lzma
import os
import struct
import sys

ALIGN = 512
P1_SIZE = 0x1000
P2_SIZE = 0x1000


def crc(data):
    """CRC-16/XMODEM in the low half, 0xCAFE marker in the high half."""
    return 0xCAFE0000 | binascii.crc_hqx(data, 0)


class Checker:
    def __init__(self):
        self.results = []

    def check(self, name, ok, detail=""):
        self.results.append({"check": name, "ok": bool(ok), "detail": detail})

    def crc(self, name, data, want):
        got = crc(data)
        self.check(name, got == want, "stored %#010x computed %#010x" % (want, got))


def u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def parse(fip):
    c = Checker()
    parts = {}
    info = {"size": len(fip), "sha256": hashlib.sha256(fip).hexdigest()}

    c.check("param1 magic", fip[:8] == b"CVBL01\n\0", repr(bytes(fip[:8])))
    # offsets follow plat/sg200x/fiptool.py, class FIP, param1
    c.crc("param1 checksum", fip[0x10:0x800], u32(fip, 0x0C))
    names = ("fip_flags_lo fip_flags_hi chip_conf_size blcp_cksum blcp_size "
             "blcp_runaddr blcp_param_loadaddr blcp_param_size bl2_cksum "
             "bl2_size bld_size param2_loadaddr").split()
    p1 = {n: u32(fip, 0xB4 + 4 * i) for i, n in enumerate(names)}
    info["param1"] = p1
    c.check("not signed, not encrypted", p1["fip_flags_lo"] & 0x3C == 0
            and not any(fip[0x800:0x1000]),
            "flags %#x" % p1["fip_flags_lo"])
    off = P1_SIZE
    if p1["blcp_size"]:
        parts["blcp"] = (off, p1["blcp_size"])
        off += p1["blcp_size"]
    parts["bl2"] = (off, p1["bl2_size"])
    c.crc("bl2 checksum", fip[off:off + p1["bl2_size"]], p1["bl2_cksum"])

    p2o = p1["param2_loadaddr"]
    parts["param2"] = (p2o, P2_SIZE)
    p2 = fip[p2o:p2o + P2_SIZE]
    c.check("param2 magic", p2[:8] == b"CVLD02\n\0", repr(bytes(p2[:8])))
    c.crc("param2 checksum", p2[12:], u32(p2, 8))
    for name, base in (("ddr_param", 0x10), ("blcp_2nd", 0x20), ("monitor", 0x30)):
        ck, load, size, run = struct.unpack_from("<4I", p2, base)
        info[name] = {"offset": load, "size": size, "runaddr": run}
        if size:
            parts[name] = (load, size)
            c.crc(name + " checksum", fip[load:load + size], ck)

    lo = u32(p2, 0x44)
    jump, magic, ck, size, run = struct.unpack_from("<I4sIIQ", fip, lo)
    parts["loader_2nd"] = (lo, size)
    info["loader_2nd"] = {"offset": lo, "size": size, "magic": magic.decode("latin1"),
                          "runaddr": run}
    c.check("loader magic", magic in (b"BL33", b"B3MA", b"B3Z4"), repr(magic))
    c.crc("loader checksum", fip[lo + 12:lo + size], ck)
    raw = {}
    if magic == b"B3MA":
        try:
            d = lzma.LZMADecompressor(lzma.FORMAT_ALONE)
            raw["loader_2nd.raw"] = d.decompress(fip[lo + 32:lo + size])
            c.check("loader unpacks", len(raw["loader_2nd.raw"]) > 0,
                    "%d bytes" % len(raw["loader_2nd.raw"]))
        except lzma.LZMAError as e:
            c.check("loader unpacks", False, str(e))

    prev_end, prev = P1_SIZE, "param1"
    for name, (o, s) in sorted(parts.items(), key=lambda kv: kv[1]):
        c.check("%s in bounds, aligned, no overlap" % name,
                o % ALIGN == 0 and o >= prev_end and o + s <= len(fip),
                "%#x..%#x after %s" % (o, o + s, prev))
        prev_end, prev = o + s, name
    c.check("no trailing data", prev_end == len(fip), "%#x of %#x" % (prev_end, len(fip)))
    info["parts"] = {n: {"offset": o, "size": s,
                         "sha256": hashlib.sha256(fip[o:o + s]).hexdigest()}
                     for n, (o, s) in parts.items()}
    info["checks"] = c.results
    blobs = {n: fip[o:o + s] for n, (o, s) in parts.items()}
    blobs.update(raw)
    return info, blobs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--extract", metavar="DIR")
    ap.add_argument("fip")
    a = ap.parse_args()
    with open(a.fip, "rb") as f:
        fip = f.read()
    try:
        info, blobs = parse(fip)
    except (struct.error, IndexError) as e:
        sys.exit("not a readable fip.bin: %s" % e)
    ok = all(r["ok"] for r in info["checks"])
    if a.json:
        print(json.dumps(info, indent=1))
    else:
        print("%s  %d bytes  sha256 %s" % (a.fip, info["size"], info["sha256"]))
        for n, p in sorted(info["parts"].items(), key=lambda kv: kv[1]["offset"]):
            run = info.get(n, {}).get("runaddr")
            print("  %-11s offset %#08x size %#08x%s" %
                  (n, p["offset"], p["size"], " run %#x" % run if run else ""))
        for r in info["checks"]:
            print("  %-4s %-45s %s" % ("ok" if r["ok"] else "FAIL", r["check"], r["detail"]))
    if a.extract:
        os.makedirs(a.extract, exist_ok=True)
        for n, b in blobs.items():
            with open(os.path.join(a.extract, n + ".bin"), "wb") as f:
                f.write(b)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
