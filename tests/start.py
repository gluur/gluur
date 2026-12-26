#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""One start of a complete SG2002 image in QEMU, in a few minutes: system, web page, and Wi-Fi with a simulated radio.

    tests/start.py IMAGE KERNEL WORK

KERNEL holds the unpacked packages linux-image and busybox-static of Debian for riscv64. QEMU=COMMAND names another program than
qemu-system-riscv64, with its options. As in qemu.py, the kernel and drivers are not those of the board: this proves nothing about the
boot loader, our kernel, video, USB or a real Wi-Fi chip.
"""
import gzip
import http.client
import lzma
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import fit  # noqa: E402
import rv1106  # noqa: E402

image, kernel, work = map(os.path.abspath, sys.argv[1:4])
MODULES = ("sdhci-pci", "mmc_block", "ext4", "vfat", "nls_cp437", "nls_ascii", "nls_utf8", "configfs", "virtio_pci", "virtio_net",
           "af_packet", "libcomposite", "tun", "nf_tables", "nft_compat", "crc32c_generic", "mac80211_hwsim")


def fail(text):
    sys.exit("FAIL: " + text)


def fat_files(disk):
    """Path -> content of the first partition (FAT16)."""
    with open(disk, "rb") as f:
        f.seek(512)
        fat = f.read(65535 * 512)
    reserved, copies, entries = struct.unpack_from("<HBH", fat, 14)
    size, per = struct.unpack_from("<H", fat, 22)[0], fat[13] * 512
    table = struct.unpack_from("<%dH" % (size * 256), fat, reserved * 512)
    top = (reserved + copies * size) * 512
    data_at, out = top + entries * 32, {}

    def chain(cluster):
        data = b""
        while 2 <= cluster < 0xfff0:
            data += fat[data_at + (cluster - 2) * per:][:per]
            cluster = table[cluster]
        return data

    def folder(data, path):
        for at in range(0, len(data), 32):
            e = data[at:at + 32]
            if not e[0]:
                break
            if e[0] in (0xe5, 0x2e) or e[11] & 8:
                continue
            name = path + (e[:8].decode("latin-1").strip() + "." + e[8:11].decode("latin-1").strip()).strip(".").lower()
            cluster, length = struct.unpack_from("<HI", e, 26)
            if e[11] & 16:
                folder(chain(cluster), name + "/")
            else:
                out[name] = chain(cluster)[:length]
    folder(fat[top:data_at], "")
    return out


def ramdisk(boot):
    original = fit.nodes(boot)["/images/ramdisk-1"]["data"]
    base = os.path.join(kernel, "usr/lib/modules")
    base = os.path.join(base, os.listdir(base)[0])
    found = {}
    for folder, _, files in os.walk(base):
        for f in files:
            if ".ko" in f:
                found[f.split(".")[0].replace("-", "_")] = os.path.join(folder, f)
    order = []

    def want(name):
        if name in order or name not in found:
            return
        data = open(found[name], "rb").read()
        data = lzma.decompress(data) if found[name].endswith(".xz") else data
        for need in re.search(rb"\0depends=([^\0]*)", data).group(1).decode().split(","):
            want(need.replace("-", "_"))
        order.append(name)
        entries["drivers/%s.ko" % name] = 0o100644, data
    entries = {"drivers": (0o40755, b"")}
    for name in MODULES:
        want(name.replace("-", "_"))
    script = "#!/busybox sh\n" + "".join("/busybox insmod /drivers/%s.ko%s\n" % (n, " radios=1" if n == "mac80211_hwsim" else "") for n in order)
    script += """/busybox mount -t devtmpfs devtmpfs /dev
i=0
while [ ! -e /dev/mmcblk0p2 ] && [ $i -lt 30 ]; do /busybox sleep 1; i=$((i + 1)); done
/busybox umount /dev
exec /busybox sh /init.board
"""
    entries["busybox"] = 0o100755, open(os.path.join(kernel, "usr/bin/busybox"), "rb").read()
    entries["init"] = 0o100755, script.encode()
    entries["init.board"] = 0o100755, fit.cpio(gzip.decompress(original))["init"]
    return original.ljust(len(original) + 3 & ~3, b"\0") + gzip.compress(rv1106.archive(entries), 1)


disk = os.path.join(work, "start.disk")
shutil.copyfile(image, disk)
os.truncate(disk, 4 << 30)
before = fat_files(disk)
with open(os.path.join(work, "start.ramdisk"), "wb") as f:
    f.write(ramdisk(before["boot.sd"]))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
linux, = [os.path.join(kernel, "boot", f) for f in os.listdir(os.path.join(kernel, "boot")) if f.startswith("vmlinu")]
console = os.path.join(work, "start.console")
begin = time.time()
machine = subprocess.Popen(
    os.environ.get("QEMU", "qemu-system-riscv64").split() +
    ["-M", "virt", "-cpu", "thead-c906", "-m", "512", "-smp", "1", "-display", "none", "-monitor", "none", "-serial", "file:" + console,
     "-kernel", linux, "-initrd", os.path.join(work, "start.ramdisk"),
     "-append", "root=/dev/mmcblk0p2 rootwait rw console=ttyS0,115200 earlycon=sbi loglevel=6",
     "-device", "sdhci-pci", "-device", "sd-card,drive=card", "-drive", "id=card,if=none,format=raw,file=" + disk,
     "-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:%d-:443" % port, "-device", "virtio-net-pci,netdev=n,romfile="],
    stdin=subprocess.DEVNULL)
try:
    tls = ssl.create_default_context()
    tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
    page = ""
    while "<html" not in page.lower():
        if time.time() - begin > float(os.environ.get("LIMIT", "500")) or machine.poll() is not None:
            fail("no page: " + open(console, errors="replace").read()[-3000:])
        time.sleep(3)
        try:
            c = http.client.HTTPSConnection("127.0.0.1", port, timeout=20, context=tls)
            c.request("GET", "/", headers={"Host": "gluur.local"})
            page = c.getresponse().read().decode(errors="replace")
        except (OSError, http.client.HTTPException):
            pass
    print("ok    the page is there after %d s (emulated)" % (time.time() - begin), flush=True)
    # The start log is written at the end of the start.
    log = ""
    while "end of the start" not in log:
        if time.time() - begin > float(os.environ.get("LIMIT", "500")):
            fail("no start log")
        time.sleep(5)
        log = "".join(v.decode(errors="replace") for k, v in fat_files(disk).items() if k.startswith("log/"))
finally:
    machine.kill()
    machine.wait()
    os.remove(disk)
with open(os.path.join(work, "start.log"), "w") as f:
    f.write(log)
text = log + open(console, errors="replace").read()
if "Wi-Fi is off" in text or "No Wi-Fi card" in text:
    fail("Wi-Fi: " + "\n".join(line for line in text.splitlines() if "Wi-Fi" in line))
if "The server connects it" not in text:
    fail("nothing about Wi-Fi in the start log")
print("ok    the simulated Wi-Fi radio is given to the server")
