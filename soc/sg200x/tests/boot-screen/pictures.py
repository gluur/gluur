#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Checks the screens of the boot loader: pictures.py GLASS [FOLDER]. GLASS is the program from glass.c. FOLDER gets a PNG file of each."""
import os
import re
import struct
import subprocess
import sys
import zlib

SCREENS = "starting trial previous other nothing hold release drive".split()
SIZES = {"cube": (128, 64), "pcie": (64, 32)}
LIMIT = {"cube": 80, "pcie": 80}  # ms for the first picture, and 60 for each that follows


def run(glass, *words):
    done = subprocess.run([glass, *words], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20)
    return done.returncode, done.stdout, done.stderr


def pictures(text):
    """[(name, lines, us)]"""
    out, lines = [], []
    for line in text.splitlines():
        head = re.fullmatch(r"(\w+) (\w+): shown, (\d+) us, .*", line)
        if head:
            out.append((head.group(2), lines, int(head.group(3))))
            lines = []
        else:
            lines.append(line)
    return out


def png(path, rows, scale):
    def part(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    raw = b"".join((b"\0" + b"".join((b"\xd8\xf0\xff" if c == "#" else b"\x08\x0c\x14") * scale for c in row)) * scale for row in rows)
    head = struct.pack(">IIBBBBB", len(rows[0]) * scale, len(rows) * scale, 8, 2, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", head) + part(b"IDAT", zlib.compress(raw, 9)) + part(b"IEND", b""))


def edges(rows):
    """The text needs one dark line around it. A title fills its lines."""
    body = [r for r in rows if r.count("#") < len(r) // 2]
    return any(r[0] == "#" or r[-1] == "#" for r in body) or "#" in rows[-1]


def main():
    glass, folder = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None
    wrong, longest, searched = [], [0, 0], 0
    for board, (width, height) in SIZES.items():
        code, text, error = run(glass, board, "none", *SCREENS)
        shown = pictures(text)
        if code or [s[0] for s in shown] != SCREENS:
            sys.exit("FAIL %s: %s" % (board, error or text[-300:]))
        for i, (name, rows, us) in enumerate(shown):
            longest[i > 0] = max(longest[i > 0], us)
            if len(rows) != height or {len(r) for r in rows} != {width} or not 20 < sum(r.count("#") for r in rows) < width * height * 2 // 3:
                wrong.append("%s %s: no picture" % (board, name))
            elif name != "drive" and edges(rows):
                wrong.append("%s %s: the text is too large" % (board, name))
            elif us > (60000 if i else LIMIT[board] * 1000):
                wrong.append("%s %s: %d us" % (board, name, us))
            if folder:
                png(os.path.join(folder, "%s-%d-%s.png" % (board, i + 1, name)), rows, 4 if board == "cube" else 8)
        # The eyes may go over the edge, the text may not. No pixel is lit for more than three quarters of the time.
        many = pictures(run(glass, board, "none", *("drive:%d" % n for n in range(240)))[1])
        above, below = (slice(0, 16), slice(50, 64)) if board == "cube" else (slice(0, 8), slice(25, 32))
        for turn in range(4):
            if len({sum(r.count("#") for r in rows[above if turn & 2 else below]) for _, rows, _ in many[turn::4]}) != 1:
                wrong.append("%s drive: the text is cut off" % board)
        if folder:
            png(os.path.join(folder, "%s-9-drive-second.png" % board), many[1][1], 4 if board == "cube" else 8)
        lit = max(sum(rows[y][x] == "#" for _, rows, _ in many) for y in range(height) for x in range(width))
        if len(many) != 240 or lit > 180:
            wrong.append("%s drive: a pixel is lit in %d of %d" % (board, lit, len(many)))
        # A display that is not there, broken lines, and one that stops at any moment: one short try, and never a second one.
        for fault in ("absent", "clock-low", "data-low", *map(str, range(0, 1100, 7))):
            code, text, error = run(glass, board, fault, "starting", "trial", "nothing")
            times = [int(t) for t in re.findall(r"not shown, (\d+) us", text)]
            full = longest[0] + 1000
            if code != 3 or error or not times or times[-1] or max(times) > (1500 if not fault.isdigit() else full):
                wrong.append("%s %s: %s %s" % (board, fault, times, error))
    for name in "", "lite", "alpha", "off", "Cube", "cube ":
        code, text, _ = run(glass, name, "none", "starting", "drive")
        if code != 3 or text.count("no pin used") != 2:
            wrong.append("%r uses pins" % name)
    code, text, _ = run(glass, "cube", "none", "unknown")
    if code != 3 or "no pin used" not in text:
        wrong.append("an unknown screen uses pins")
    # Which display is there? On an alpha board the shared lines are never touched, and in doubt there is no display.
    for board, fault, want in (("cube", "none", "0 cube 1"), ("pcie", "none", "0 pcie 1"), ("lite", "none", "0 none 0"), ("alpha", "none", "1 none 0"),
                               ("alpha", "slow", "1 none 0"), ("cube", "alpha-low", "0 cube 1"), ("pcie", "alpha-low", "0 pcie 1"),
                               ("cube", "absent", "0 none 0"), ("cube", "all", "0 none 0"), ("cube", "clock-low", "0 none 0"),
                               ("pcie", "data-low", "0 none 0"), ("lite", "slow", "0 none 0")):
        code, text, error = run(glass, "find", board, fault)
        got = re.fullmatch(r"alpha (\d), (\d+) us\ndisplay (\w+), (\d+) us\nshown (\d)\n", text)
        if code or not got or "%s %s %s" % got.group(1, 3, 5) != want or int(got.group(4)) > 2000:
            wrong.append("find %s %s: %r %s" % (board, fault, text, error))
        elif fault == "none":
            searched = max(searched, int(got.group(4)))
    if wrong:
        sys.exit("\n".join("FAIL " + w for w in wrong[:20]))
    print("%d screens on 2 displays; the first takes %.0f ms, each other one up to %.0f ms, the search %.1f ms" % (len(SCREENS), longest[0] / 1000, longest[1] / 1000, searched / 1000))


if __name__ == "__main__":
    main()
