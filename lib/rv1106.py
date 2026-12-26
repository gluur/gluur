# SPDX-License-Identifier: GPL-3.0-only
"""Puts the inputs together into a test card for the Luckfox PicoKVM (RV1106). See build-image.sh and picokvm/README.md.

    32 KiB   first stage: header, Rockchip's memory file, SPL
     8 MiB   U-Boot, where the SPL looks if there is no partition with the name "uboot"
    16 MiB   the one partition, FAT16
"""
import gzip
import hashlib
import os
import re
import stat
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fat16  # noqa: E402
import image  # noqa: E402
from image import fail, read  # noqa: E402

BLOCK = 512
FAT_AT, FAT_SIZE = 32768, 65528
TOP = os.path.join(image.HERE, "..")
MEMORY = os.path.join(TOP, "firmware", "rv1106", "rv1106_ddr_924MHz_v1.16.bin")
MEMORY_SUM = "edd25584df4b84c692b054528fd277db34ac64337676defcad84461e720fe276"
SPL_MAX = 0x28000


def padded(data, size):
    return data + bytes(-len(data) % size)


def first_stage(memory, spl):
    """The boot ROM reads this at sector 64: a header of 2 KiB with the place, size and hash of two programs, then the programs."""
    head = bytearray(4 * BLOCK)
    struct.pack_into("<4s4xII", head, 0, b"RKNS", 2 << 16 | 384, 1)
    at, body = 4, b""
    for number, part in enumerate((memory, spl)):
        part = padded(part, 2048)
        blocks = len(part) // BLOCK
        entry = struct.pack("<IIII8x64s", blocks << 16 | at, 0xffffffff, 0, number + 1, hashlib.sha256(part).digest())
        head[120 + number * 88:120 + (number + 1) * 88] = entry
        at += blocks
        body += part
    head[1536:1568] = hashlib.sha256(head[:1536]).digest()
    return bytes(head) + body


def static_arm(name, data):
    """Refuses all but 32-bit ARM programs that need no other files."""
    if data[:5] != b"\x7fELF\x01" or struct.unpack_from("<H", data, 18)[0] != 40:
        fail(name + " is not a program for 32-bit ARM")
    at, size, count = struct.unpack_from("<I", data, 28)[0], *struct.unpack_from("<HH", data, 42)
    if any(struct.unpack_from("<I", data, at + n * size)[0] == 3 for n in range(count)):
        fail(name + " is not linked statically")
    return data


def archive(entries):
    """cpio, "newc": path -> (mode, content)."""
    out = b""
    names = sorted(entries) + ["TRAILER!!!"]
    for number, name in enumerate(names, 1):
        mode, content = entries.get(name, (0, b""))
        fields = (number, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(name) + 1, 0)
        out += padded(b"070701" + b"".join(b"%08x" % f for f in fields) + name.encode() + b"\0", 4) + padded(content, 4)
    return padded(out, BLOCK)


def main():
    args = sys.argv[1:]
    if len(args) not in (2, 3) or args[1] != "picokvm":
        sys.exit("usage: build-image.sh INPUTS picokvm [FOLDER]")
    inputs = image.Inputs(args[0])
    name = image.image_name(args[1])
    version = name[len("gluur-picokvm-"):-len(".img")]
    memory = read(MEMORY)
    if hashlib.sha256(memory).hexdigest() != MEMORY_SUM:
        fail("firmware/rv1106: not the memory file that we know")
    for unknown in "authorized_keys", "flags":
        if inputs.has(unknown):
            fail(unknown + " is not supported for this device")

    spl, uboot = inputs.file("spl.bin"), inputs.file("u-boot.itb")
    if len(spl) > SPL_MAX:
        fail("spl.bin has %d bytes; the start loads at most %d" % (len(spl), SPL_MAX))
    if uboot[:4] != b"\xd0\x0d\xfe\xed" or len(uboot) > (FAT_AT * BLOCK) - (8 << 20):
        fail("u-boot.itb is not a U-Boot image, or too large")
    kernel, tree = inputs.file("zimage"), inputs.file("board.dtb")
    if kernel[36:40] != b"\x18\x28\x6f\x01":
        fail("zimage is not a kernel for 32-bit ARM")
    if tree[:4] != b"\xd0\x0d\xfe\xed" or b"luckfox,picokvm" not in tree:
        fail("board.dtb is not the device tree of the PicoKVM")

    usb_id = (inputs.file("usb-id", required=False) or b"").decode().strip().lower()
    private = inputs.file("private-image", required=False)
    if usb_id and not re.fullmatch(r"(?!0000)[0-9a-f]{4}:[0-9a-f]{4}", usb_id):
        fail("usb-id must be like 1234:abcd")
    if usb_id and image.is_test_number(usb_id) and not private:
        fail("%s is a USB number for private tests and may not be in a released image" % usb_id)

    # The small system, all of it in memory
    root = {}

    def add(path, content, mode=0o644):
        parent = os.path.dirname(path)
        if parent and parent not in root:
            add(parent, None, 0o755)
        root[path] = (stat.S_IFREG | mode, content) if content is not None else (stat.S_IFDIR | mode, b"")

    for folder in "dev", "proc", "sys", "etc", "tmp", "bin":
        add(folder, None, 0o755)
    add("bin/busybox", static_arm("busybox", inputs.file("busybox")), 0o755)
    add("gluur", static_arm("server/gluur", inputs.file("server/gluur")), 0o755)
    add("init", read(os.path.join(TOP, "picokvm", "init")), 0o755)
    add("etc/udhcpc", read(os.path.join(TOP, "picokvm", "udhcpc")), 0o755)
    add("etc/passwd", b"root:x:0:0::/:/bin/sh\n")
    add("version", version.encode() + b"\n")
    add("usb-id", usb_id.encode())
    modules = inputs.tree("modules")
    releases = {m.split("/")[0] for m in modules}
    if len(releases) != 1:
        fail("modules/ must have one kernel release, found: " + (", ".join(sorted(releases)) or "nothing"))
    release = releases.pop()
    for path, data in modules.items():
        found = re.search(rb"vermagic=(\S+)", data) if path.endswith(".ko") else None
        if path.endswith(".ko") and (not found or found.group(1).decode() != release):
            fail("%s is not for kernel %s" % (path, release))
        add("lib/modules/" + path, data)

    text = ["Gluur test card " + version + " for the Luckfox PicoKVM", "kernel: " + release]
    text += ["PRIVATE IMAGE: do not release"] if private else []
    text += ["USB number: " + (usb_id or "none"), "", "After the start there are files report-1.txt to report-4.txt here.",
             "They contain the network address of the device.", "", "sha256 of the inputs:"]
    text += ["%s  %s" % (v, k) for k, v in sorted(inputs.sums.items())]
    text += ["%s  %s" % (MEMORY_SUM, os.path.basename(MEMORY))]
    manifest = ("\n".join(text) + "\n").encode()
    files = [("zimage", kernel), ("board.dtb", tree), ("initrd.gz", gzip.compress(archive(root), 9, mtime=0)),
             # The system writes only to a partition with this file.
             ("gluur-test-card", version.encode() + b"\n"), ("manifest.txt", manifest),
             ("rockchip-licence.txt", read(os.path.join(os.path.dirname(MEMORY), "LICENSE.rockchip")))]
    try:
        fat, free = fat16.make(FAT_SIZE, "GLUUR", files)
    except ValueError as e:
        fail(str(e))

    start = first_stage(memory, spl)
    disk = bytearray(FAT_AT * BLOCK)
    # Type 0x0e: FAT16 with block numbers.
    disk[446:462] = image.partition(False, 0x0e, FAT_AT, FAT_SIZE)
    disk[510:512] = b"\x55\xaa"
    disk[64 * BLOCK:64 * BLOCK + len(start)] = start
    disk[8 << 20:(8 << 20) + len(uboot)] = uboot
    disk += fat
    folder = args[2] if len(args) == 3 else os.path.normpath(os.path.join(TOP, "out"))
    os.makedirs(folder, exist_ok=True)
    digest = hashlib.sha256(disk).hexdigest()
    with open(os.path.join(folder, name), "wb") as f:
        f.write(disk)
    with open(os.path.join(folder, name + ".sha256"), "w") as f:
        f.write("%s  %s\n" % (digest, name))
    with open(os.path.join(folder, name + ".manifest.txt"), "wb") as f:
        f.write(manifest)
    print("%s  %s\nkernel %s, %d MB, %d MB free in the partition" % (digest, os.path.join(folder, name), release, len(disk) >> 20, free >> 20))
    print("WARNING: only for tests; this image has never started on a real board")
    if private:
        print("WARNING: PRIVATE IMAGE, do not release it" + (" (USB number %s)" % usb_id if usb_id else ""))


if __name__ == "__main__":
    main()
