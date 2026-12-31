#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Check boot.sd against what the U-Boot on the NanoKVM cards needs.

usage: check_bootsd.py boot.sd board System.map Image
"""
import hashlib
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'lib'))
import kernel_file  # noqa: E402


def fdt(b):
    """Parse a flattened device tree to nested dicts."""
    off_s, off_n = struct.unpack('>II', b[8:12] + b[12:16])
    p, stack, root = off_s, [], None
    while True:
        t, = struct.unpack('>I', b[p:p + 4])
        p += 4
        if t == 1:
            e = b.index(b'\0', p)
            n = {}
            if stack:
                stack[-1][b[p:e].decode()] = n
            else:
                root = n
            stack.append(n)
            p = (e + 4) & ~3
        elif t == 2:
            stack.pop()
        elif t == 3:
            ln, no = struct.unpack('>II', b[p:p + 8])
            e = b.index(b'\0', off_n + no)
            stack[-1][b[off_n + no:e].decode()] = b[p + 8:p + 8 + ln]
            p = (p + 8 + ln + 3) & ~3
        elif t == 9:
            return root


def num(v):
    return int.from_bytes(v, 'big')


bad = 0


def check(name, got, ok, want):
    global bad
    bad |= not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got} (needs {want})")


path, board, smap, image = sys.argv[1:]
raw = open(path, 'rb').read()
f = fdt(raw)
img = f['images']
conf = 'config-' + board
check('configurations', list(f['configurations']),
      list(f['configurations']) == [conf], conf)
c = f['configurations'][conf]
k, r, d = (img[c[x].rstrip(b'\0').decode()] for x in
           ('kernel', 'ramdisk', 'fdt'))
check('kernel load', hex(num(k['load'])), num(k['load']) == 0x82800000,
      '0x82800000, behind boot.sd while it loads')
check('kernel entry', hex(num(k['entry'])), num(k['entry']) == 0x82800000,
      '0x82800000')
check('kernel compression', k['compression'], k['compression'] == b'none\0',
      'none: our loader unpacks it')
check('packed kernel', len(k['data']), kernel_file.is_packed(k['data']), 'our loader and LZ4')
linux = kernel_file.unpack(k['data'])
check('unpacked kernel', len(linux), linux == open(image, 'rb').read(), 'the same as Image')
to = int.from_bytes(k['data'][40:48], 'little')
check('place of the kernel', hex(to), to == 0x80200000, '0x80200000')
# Its partition on the card has 16 MB. A fifth of it stays free, so that a later
# kernel also fits.
limit = (16 << 20) * 8 // 10
check('boot.sd size', len(raw), len(raw) <= limit,
      f'at most {limit}, 80% of its partition')
syms = {l.split()[2]: int(l.split()[0], 16) for l in open(smap)}
start = syms.get('_start', syms.get('_stext'))
mem = syms['_end'] - start
check('kernel in memory, with bss', mem, max(mem, len(linux)) <= 22 << 20,
      'at most 23068672, below boot.sd at 0x81800000')
for name, n in (('kernel', k), ('ramdisk', r), ('fdt', d)):
    h = next(v for q, v in n.items() if q.startswith('hash'))
    algo = h['algo'].rstrip(b'\0').decode()
    val = (struct.pack('>I', zlib.crc32(n['data'])) if algo == 'crc32'
           else hashlib.new(algo, n['data']).digest())
    check(f'{name} {algo}', val.hex()[:16], val == h['value'], 'its own data')

t = fdt(d['data'])


def find(n, want, pre=''):
    for q, v in n.items():
        if isinstance(v, dict):
            if want(q, v):
                yield pre + '/' + q, v
            yield from find(v, want, pre + '/' + q)


video = [v for q, v in find(t['reserved-memory'], lambda q, v: q == 'video')]
check('video memory', [hex(num(v['size'])) for v in video],
      len(video) == 1 and num(video[0]['size']) == 75 << 20, '0x4b00000')
m = next(v for q, v in find(t, lambda q, v: q.startswith('memory@')))
half = len(m['reg']) // 2
memory = [num(m['reg'][:half]), num(m['reg'][half:])]
check('memory', list(map(hex, memory)), memory == [0x80000000, 0xfe00000],
      '0x80000000, 0xfe00000')
sd = [v for q, v in find(t, lambda q, v: q == 'mmc@4310000')]
check('SD card clock', [num(v['max-frequency']) for v in sd],
      len(sd) == 1 and num(sd[0]['max-frequency']) == 25000000, 25000000)
sys.exit(bad)
