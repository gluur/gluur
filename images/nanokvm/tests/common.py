# SPDX-License-Identifier: GPL-3.0-only
"""What the tests in QEMU share."""
import gzip
import struct

import cpio

# What Linux does itself if the ramdisk has no /init. Needed here because the drivers of another kernel have to be loaded first.
AS_THE_KERNEL = b"""#!/busybox sh
/busybox mkdir -p /proc /root
/busybox mount -t proc proc /proc
root=$(/busybox sed -n 's/.*root=\\([^ ]*\\).*/\\1/p' /proc/cmdline)
/busybox mount -t devtmpfs devtmpfs /dev
/busybox mount -o rw "$root" /root || exec /busybox sh
/busybox umount /proc
/busybox mount --move /dev /root/dev
exec /busybox switch_root /root /sbin/init
"""


def first_script(ramdisk):
    """What starts the system, from the ramdisk in boot.sd"""
    files = cpio.read(gzip.decompress(ramdisk) if ramdisk[:2] == b"\x1f\x8b" else ramdisk)
    return files.get("init", AS_THE_KERNEL)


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
