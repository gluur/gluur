# SPDX-License-Identifier: BSD-3-Clause
"""What the tests in QEMU share."""
import gzip
import hashlib
import os
import shutil
import struct
import subprocess
import zlib

import cpio
import squashfs

os.environ["PATH"] += ":/usr/sbin:/sbin:/opt/homebrew/opt/e2fsprogs/sbin:/usr/local/opt/e2fsprogs/sbin"
crc32 = zlib.crc32
MB = 1 << 20
# Where everything is on a card, in bytes. Written again here, so that a wrong place in the image is found.
SETTINGS, MARK, SYSTEM, KERNEL, KERNEL_B, SYSTEM_B, STATE, DATA = (n * MB for n in (32, 48, 49, 306, 322, 338, 594, 1618))
STATE_SIZE = 1024 * MB
# What the boot loader gives the kernel for system a, as card/uEnv.txt says it, but for the serial port: QEMU has only one
COMMAND_LINE = "root=/dev/mmcblk0p2 rootwait ro console=ttyS0,115200 earlycon=sbi loglevel=6 panic=10 gluur.system=a gluur.start=kept"

# What Linux does itself if the ramdisk has no /init. Needed here because the drivers of another kernel have to be loaded first.
AS_THE_KERNEL = b"""#!/busybox sh
/busybox mkdir -p /proc /root
/busybox mount -t proc proc /proc
root=$(/busybox sed -n 's/.*root=\\([^ ]*\\).*/\\1/p' /proc/cmdline)
/busybox mount -t devtmpfs devtmpfs /dev
/busybox mount -t squashfs -o ro "$root" /root || exec /busybox sh
/busybox umount /proc
/busybox mount --move /dev /root/dev
exec /busybox switch_root /root /sbin/init
"""


def partitions(disk):
    """number -> (start, size) in bytes, from the tables on the card"""
    with open(disk, "rb") as f:
        def entries(sector):
            f.seek(sector * 512 + 446)
            table = f.read(66)
            if table[64:] != b"\x55\xaa":
                raise SystemExit("FAIL: no partition table at sector %d" % sector)
            return [struct.unpack_from("<4xB3xII", table, 16 * n) for n in range(4)]
        found, base = {}, 0
        for n, (kind, start, count) in enumerate(entries(0), 1):
            if kind:
                found[n] = start * 512, count * 512
                base = start if kind == 5 else base
        at, n = base, 5
        while at:
            (kind, start, count), (link, following, _) = entries(at)[:2]
            if kind:
                found[n] = (at + start) * 512, count * 512
            at, n = base + following if link else 0, n + 1
    return found


def copy(old, new):
    """Holes stay holes, where the machine can do that."""
    if shutil.which("cp") and subprocess.run(["cp", "--sparse=always", old, new], stderr=subprocess.DEVNULL).returncode == 0:
        return
    shutil.copyfile(old, new)


def kernel(disk):
    """The boot.sd of system a"""
    with open(disk, "rb") as f:
        f.seek(KERNEL)
        head = f.read(8)
        f.seek(KERNEL)
        return f.read(struct.unpack(">I", head[4:])[0])


def system(disk, at=SYSTEM):
    """path -> (mode, content) of a system on the card"""
    with open(disk, "rb") as f:
        f.seek(at)
        length = squashfs.size(f.read(96))
        if not length:
            raise SystemExit("FAIL: no squashfs file system at %d MB" % (at >> 20))
        f.seek(at)
        return squashfs.read(f.read(length))


def time_of(disk, at=SYSTEM):
    """The time of all files of a system. The device takes it as the time of day if it knows nothing better."""
    with open(disk, "rb") as f:
        f.seek(at + 8)
        return struct.unpack("<I", f.read(4))[0]


def state(disk, command):
    """What debugfs says about the partition with settings and logs"""
    return subprocess.run(["debugfs", "-R", command, "%s?offset=%d" % (disk, STATE)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout


def start_logs(disk):
    """The start logs, the oldest first"""
    names = sorted(line.split("/")[5] for line in state(disk, "ls -p /log").decode(errors="replace").splitlines() if "/start-" in line)
    return [state(disk, "cat /log/" + name).decode(errors="replace") for name in names]


def first_script(ramdisk):
    """What starts the system, from the ramdisk in boot.sd"""
    files = cpio.read(gzip.decompress(ramdisk) if ramdisk[:2] == b"\x1f\x8b" else ramdisk)
    return files.get("init", AS_THE_KERNEL)


def write_fit(tree):
    """The nodes of an image of U-Boot, as fit.nodes gives them, as a file again, with new checksums"""
    names, out, open_nodes = bytearray(), bytearray(), []

    def close(to):
        while len(open_nodes) > to:
            open_nodes.pop()
            out.extend(struct.pack(">I", 2))
    for path, node in tree.items():
        parts = path.split("/")
        close(len(parts) - 1)
        open_nodes.append(parts[-1])
        name = parts[-1].encode() + b"\0"
        out.extend(struct.pack(">I", 1) + name.ljust(len(name) + 3 & ~3, b"\0"))
        if "/hash" in path:
            data, algo = tree[path.rsplit("/", 1)[0]]["data"], node["algo"].rstrip(b"\0").decode()
            node = dict(node, value=struct.pack(">I", zlib.crc32(data)) if algo == "crc32" else hashlib.new(algo, data).digest())
        for key, value in node.items():
            at = names.find(b"\0" + key.encode() + b"\0") + 1 if names else -1
            if at < 1:
                names.extend(b"" if names else b"\0")
                at = len(names)
                names.extend(key.encode() + b"\0")
            out.extend(struct.pack(">III", 3, len(value), at) + value.ljust(len(value) + 3 & ~3, b"\0"))
    close(0)
    out.extend(struct.pack(">I", 9))
    head = struct.pack(">10I", 0xd00dfeed, 56 + len(out) + len(names), 56, 56 + len(out), 40, 17, 16, 0, len(names), len(out))
    return head + bytes(16) + bytes(out) + bytes(names)


def dns_name(packet, at):
    """The name at this place, and where the next thing begins."""
    parts, after = [], None
    while packet[at]:
        if packet[at] >= 0xC0:
            after = after or at + 2
            at = struct.unpack_from(">H", packet, at)[0] & 0x3FFF
        else:
            parts.append(packet[at + 1:at + 1 + packet[at]].decode(errors="replace"))
            at += 1 + packet[at]
    return ".".join(parts), after or at + 1


def heard(dump):
    """Names with addresses that were announced with mDNS, and host names in DHCP, from a file with network packets."""
    names, asked, at = {}, set(), 24
    while at + 16 <= len(dump):
        size = struct.unpack_from("<I", dump, at + 8)[0]
        frame, at = dump[at + 16:at + 16 + size], at + 16 + size
        if at > len(dump):
            break  # QEMU is still writing this one
        if len(frame) < 42 or frame[12:14] != b"\x08\0" or frame[23] != 17:
            continue
        udp = 14 + (frame[14] & 15) * 4
        port, data = struct.unpack_from(">H", frame, udp + 2)[0], frame[udp + 8:]
        if port == 67:
            option = 240
            while option + 1 < len(data) and data[option] != 255:
                if data[option] == 12:
                    asked.add(data[option + 2:option + 2 + data[option + 1]].decode())
                option += 2 + data[option + 1] if data[option] else 1
        elif port == 5353 and data[2] & 0x80:
            questions, answers = struct.unpack_from(">HH", data, 4)
            place = 12
            for _ in range(questions):
                place = dns_name(data, place)[1] + 4
            for _ in range(answers):
                name, place = dns_name(data, place)
                kind, _, _, length = struct.unpack_from(">HHIH", data, place)
                place += 10
                if kind in (1, 28):
                    names.setdefault(name.removesuffix(".local"), set()).add(".".join(map(str, data[place:place + 4])) if kind == 1 else "IPv6")
                place += length
    return names, asked
