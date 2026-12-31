#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Checks the pictures of the boot loader on a panel made of software: pictures.py GLASS PICTURES USB-PICTURES [FOLDER]. GLASS is the program from
glass.c. FOLDER gets a PNG file of each, as somebody sees it."""
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import zlib

SCREENS = "starting trial previous other nothing".split()
USB = "usb installing checking".split()
# The bar in panel.h: width, height, top, and its colours
BAR = 180, 5, 231, 0xfe66, 0x4208
PANELS = {"picokvm": (240, 240), "jetkvm": (240, 280)}


def run(glass, panel, file, *words):
    done = subprocess.run([glass, *map(str, PANELS[panel]), "20" if panel == "jetkvm" else "0", file, *words], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    return done.returncode, done.stdout, done.stderr.decode()


def unpack(data):
    """{(name, width, height): [pixels]}, written again here without a look at panel.c"""
    out, at = {}, 12
    for _ in range(struct.unpack_from("<I", data, 8)[0]):
        name, width, height, length = struct.unpack_from("<12s2HI", data, at)
        body, pixels = data[at + 20:at + 20 + length], []
        for color, more in struct.iter_unpack("<HB", body):
            pixels += [color] * (more + 1)
        assert len(pixels) == width * height
        out[name.rstrip(b"\0").decode(), width, height] = pixels
        at += 20 + length
    assert at == len(data)
    return out


def seen(raw, width, height):
    """The glass as somebody sees it: the JetKVM's lies on its side, the PicoKVM's is upside down (Turn in crates/tiny-screen)"""
    glass = struct.unpack(">%dH" % (width * height), raw)
    if width == height:
        return list(reversed(glass))
    return [glass[x * width + width - 1 - y] for y in range(width) for x in range(height)]


def png(path, width, height, pixels):
    def part(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    def color(v):
        r, g, b = v >> 11, v >> 5 & 63, v & 31
        return bytes((r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2))
    raw = b"".join(b"\0" + b"".join(map(color, pixels[y * width:][:width])) for y in range(height))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw, 9)) + part(b"IEND", b""))


def check_usb(glass, file, folder):
    """The helper for installing over USB: its pictures, and the bar below the text"""
    with open(file, "rb") as f:
        all_ = unpack(f.read())
    if len(all_) != len(PANELS) * len(USB):
        sys.exit("FAIL: %d pictures for USB" % len(all_))
    wide, high, top, bright, dark = BAR
    for panel, (width, height) in PANELS.items():
        size = height, width
        left = (height - wide) // 2
        for name in USB:
            for n in (None, 0, 1, 3, 77, wide):
                code, raw, text = run(glass, panel, file, name, "light", *([] if n is None else ["bar=%d" % n]))
                want = list(all_[(name, *size)])
                for y in range(top, top + high if n is not None else 0):
                    row = want[y * height + left:][:wide]
                    if len(set(row)) != 1:
                        sys.exit("FAIL %s %s: the bar covers the text" % (panel, name))
                    want[y * height + left:y * height + left + wide] = [bright] * n + [dark] * (wide - n)
                if code or "lit 1" not in text or seen(raw, width, height) != want:
                    sys.exit("FAIL %s %s, bar %s: %s" % (panel, name, n, text))
                if folder and n in (None, 77):
                    png(os.path.join(folder, "%s-%s%s.png" % (panel, name, "-bar" if n else "")), *size, want)


def main():
    glass, file, usb = sys.argv[1:4]
    folder = sys.argv[4] if len(sys.argv) > 4 else None
    check_usb(glass, usb, folder)
    with open(file, "rb") as f:
        data = f.read()
    all_, longest = unpack(data), {}
    if len(all_) != len(PANELS) * len(SCREENS):
        sys.exit("FAIL: %d pictures" % len(all_))
    for panel, (width, height) in PANELS.items():
        size = height, width
        for name in SCREENS:
            code, raw, text = run(glass, panel, file, name, "later", "later", "later")
            if code or "lit 1 inverted 1" not in text:
                sys.exit("FAIL %s %s: %s" % (panel, name, text))
            picture = seen(raw, width, height)
            if picture != all_[(name, *size)]:
                sys.exit("FAIL %s %s: another picture" % (panel, name))
            longest[panel] = int(re.search(r": (\d+) us", text).group(1))
            if folder:
                png(os.path.join(folder, "%s-%s.png" % (panel, name)), *size, picture)
        # One picture after another, and the light only at the end
        code, raw, text = run(glass, panel, file, "starting", "later", "later", "nothing", "light")
        if code or seen(raw, width, height) != all_[("nothing", *size)] or "lit 1" not in text:
            sys.exit("FAIL %s, two pictures: %s" % (panel, text))
        code, _, text = run(glass, panel, file, "unknown", "light")
        if code != 3 or "lit 0" not in text:
            sys.exit("FAIL %s, a picture that is not there: %s" % (panel, text))
    # A damaged file: a wrong picture or none, but never a crash.
    rng = random.Random(1106)
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, "pictures.bin")
        for n in range(300):
            wrong = bytearray(data)
            if n % 3 == 0:
                del wrong[rng.randrange(len(wrong)):]
            else:
                for _ in range(rng.choice((1, 3))):
                    wrong[rng.randrange(40) if n % 3 == 1 else rng.randrange(len(wrong))] = rng.randrange(256)
            with open(path, "wb") as f:
                f.write(wrong)
            code, _, text = run(glass, rng.choice(list(PANELS)), path, rng.choice(SCREENS))
            if code not in (0, 3):
                sys.exit("FAIL, damaged file %d: %s" % (n, text[-1500:]))
    print("%d pictures on 2 panels; the first takes %s" % (len(all_), " and ".join("%.0f ms on the %s" % (us / 1000, p) for p, us in longest.items())))


if __name__ == "__main__":
    main()
