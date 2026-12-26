# SPDX-License-Identifier: GPL-3.0-only
"""Archives for the start of Linux (initramfs), "newc"."""


def _padded(data, size):
    return data + bytes(-len(data) % size)


def write(system):
    """system: path -> (mode with type, content)"""
    out = b""
    entries = [(path.lstrip("/"), mode, content) for path, (mode, content) in sorted(system.items())]
    for number, (name, mode, content) in enumerate(entries + [("TRAILER!!!", 0, b"")], 1):
        fields = (number, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(name) + 1, 0)
        out += _padded(b"070701" + b"".join(b"%08x" % f for f in fields) + name.encode() + b"\0", 4) + _padded(content, 4)
    return _padded(out, 512)


def read(data):
    """Name -> content of the files"""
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
