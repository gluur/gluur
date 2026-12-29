#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""One start of a complete NanoKVM image in QEMU, in a few minutes: what a new owner sees, and Wi-Fi with a simulated radio.

    images/nanokvm/tests/start.py IMAGE KERNEL WORK

KERNEL is one of these:
- a folder with the unpacked packages linux-image and busybox-static of Debian for riscv64. Its drivers are loaded first, and then the
  ramdisk of the image goes on.
- a kernel file (Image) with the drivers for squashfs, loop, ext4, vfat, sdhci-pci and virtio-net inside. Then the ramdisk of the image is
  used as it is. There is no simulated radio.

An SSH key in the image is taken away from the copy that starts, so that it is like an image for everybody. QEMU=COMMAND names another
program than qemu-system-riscv64, with its options. As in qemu.py, the kernel and drivers are not those of the board: this proves nothing
about the boot loader, our kernel, video, USB or a real Wi-Fi chip.
"""
import gzip
import http.client
import json
import lzma
import os
import re
import socket
import ssl
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import cpio  # noqa: E402
import fat16  # noqa: E402
import fit  # noqa: E402
import kernel as options  # noqa: E402

LIMIT = float(os.environ.get("LIMIT", "500"))
MODULES = ("crc32c_generic", "sdhci-pci", "mmc_block", "squashfs", "loop", "nf_tables", "ext4", "vfat", "nls_cp437", "nls_ascii", "nls_utf8", "configfs", "virtio_pci", "virtio_net",
           "af_packet", "libcomposite", "mac80211_hwsim", "softdog")
P1, P1_SIZE = 512, 65535 * 512
SECRET = "Secret-word-1"


def fail(text):
    sys.exit("FAIL: " + text)


def fat_files(disk):
    """Path -> content of the first partition"""
    with open(disk, "rb") as f:
        f.seek(P1)
        return fat16.read(f.read(P1_SIZE))


def without_key(disk):
    """Takes authorized_keys off the first partition of a card. True if there was one."""
    with open(disk, "r+b") as f:
        f.seek(P1)
        head = f.read(512)
        reserved, copies, entries, size = int.from_bytes(head[14:16], "little"), head[16], int.from_bytes(head[17:19], "little"), int.from_bytes(head[22:24], "little")
        folder = P1 + (reserved + copies * size) * 512
        for at in range(folder, folder + entries * 32, 32):
            f.seek(at)
            entry = f.read(32)
            if entry[:6] == b"AUTHOR" and entry[11] != 0x0f:
                f.seek(at)
                f.write(b"\xe5")
                return True
    return False


def ramdisk(kernel, boot):
    original = fit.nodes(boot)["/images/ramdisk-1"]["data"]
    if os.path.isfile(kernel):
        return original
    base = os.path.join(kernel, "usr/lib/modules")
    base = os.path.join(base, os.listdir(base)[0])
    found = {}
    for folder, _, files in os.walk(base):
        for f in files:
            if ".ko" in f:
                found[f.split(".")[0].replace("-", "_")] = os.path.join(folder, f)
    order, entries = [], {"drivers": (0o40755, b"")}

    def want(name):
        if name in order or name not in found:
            return
        with open(found[name], "rb") as f:
            data = f.read()
        data = lzma.decompress(data) if found[name].endswith(".xz") else data
        for need in re.search(rb"\0depends=([^\0]*)", data).group(1).decode().split(","):
            want(need.replace("-", "_"))
        order.append(name)
        entries["drivers/%s.ko" % name] = 0o100644, data
    for name in MODULES:
        want(name.replace("-", "_"))
    script = "#!/busybox sh\n" + "".join("/busybox insmod /drivers/%s.ko%s\n" % (n, " radios=1" if n == "mac80211_hwsim" else "") for n in order)
    script += """/busybox mount -t devtmpfs devtmpfs /dev
i=0
while [ ! -e /dev/mmcblk0p2 ] && [ $i -lt 30 ]; do /busybox sleep 1; i=$((i + 1)); done
/busybox umount /dev
exec /busybox sh /init.board
"""
    with open(os.path.join(kernel, "usr/bin/busybox"), "rb") as f:
        entries["busybox"] = 0o100755, f.read()
    entries["init"] = 0o100755, script.encode()
    entries["init.board"] = 0o100755, common.first_script(original)
    return original.ljust(len(original) + 3 & ~3, b"\0") + gzip.compress(cpio.write(entries), 1)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ask(port, method, path, body=None, cookie=""):
    tls = ssl.create_default_context()
    tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
    c = http.client.HTTPSConnection("127.0.0.1", port, timeout=30, context=tls)
    host = "127.0.0.1:%d" % port
    try:
        c.request(method, path, json.dumps(body) if body is not None else None,
                  {"Host": host, "Origin": "https://" + host, "Content-Type": "application/json", "Cookie": cookie})
        r = c.getresponse()
        return r.status, r.read().decode(errors="replace"), (r.getheader("Set-Cookie") or "").split(";")[0]
    finally:
        c.close()


def look_up(port, name, pcap):
    """The seconds until avahi answers for the IPv4 and for the IPv6 address of the name; None: no answer. Programs wait for both.
    QEMU does not let the answer out of its network, so it is read from the recorded packets."""
    question = b"".join(bytes([len(w)]) + w.encode() for w in name.split(".")) + b"\0"
    seconds = {}
    for what, kind in ("IPv4", 1), ("IPv6", 28):
        begin, seconds[what] = time.time(), None
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(struct.pack(">6H", kind, 0, 1, 0, 0, 0) + question + struct.pack(">2H", kind, 1), ("127.0.0.1", port))
        # The question again, and behind it the first answer: the name, as two bytes that point to it, and the kind
        want = re.compile(re.escape(struct.pack(">3H", kind, 0x8400, 1)) + b"\0[^\0].{4}" + re.escape(question + struct.pack(">2H", kind, 1) + b"\xc0\x0c" + struct.pack(">H", kind)), re.S)
        while seconds[what] is None and time.time() - begin < 3:
            time.sleep(0.05)
            with open(pcap, "rb") as f:
                if want.search(f.read()):
                    seconds[what] = time.time() - begin
    return seconds


def ssh_answers(port):
    try:
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            s.settimeout(5)
            return s.recv(10).startswith(b"SSH-")
    except OSError:
        return False


def start(image, kernel, work):
    """Starts the image once, as a new owner does. What was seen:
    page, seconds, first (makes the administrator), second (another one is refused), login, state, ssh, names, log, look_up, console"""
    image, kernel, work = map(os.path.abspath, (image, kernel, work))
    if os.path.isfile(kernel):
        options.check(kernel, image)
    disk, console, pcap = (os.path.join(work, "start." + n) for n in ("disk", "console", "pcap"))
    common.copy(image, disk)
    os.truncate(disk, 4 << 30)
    without_key(disk)
    with open(os.path.join(work, "start.ramdisk"), "wb") as f:
        f.write(ramdisk(kernel, common.kernel(disk)))
    linux = kernel
    if os.path.isdir(kernel):
        linux, = [os.path.join(kernel, "boot", f) for f in os.listdir(os.path.join(kernel, "boot")) if f.startswith("vmlinu")]
    port, ssh, mdns, begin = free_port(), free_port(), free_port(), time.time()
    seen = {"page": "", "ssh": False}
    machine = subprocess.Popen(
        os.environ.get("QEMU", "qemu-system-riscv64").split() +
        ["-M", "virt", "-cpu", "thead-c906", "-m", "512", "-smp", "1", "-display", "none", "-monitor", "none", "-serial", "file:" + console,
         "-kernel", linux, "-initrd", os.path.join(work, "start.ramdisk"),
         "-append", common.COMMAND_LINE,
         "-device", "sdhci-pci", "-device", "sd-card,drive=card", "-drive", "id=card,if=none,format=raw,file=" + disk,
         "-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:%d-:443,hostfwd=tcp:127.0.0.1:%d-:22,hostfwd=udp:127.0.0.1:%d-:5353" % (port, ssh, mdns),
         "-device", "virtio-net-pci,netdev=n,romfile=", "-object", "filter-dump,id=d,netdev=n,file=" + pcap],
        stdin=subprocess.DEVNULL)

    def text_of_console():
        with open(console, errors="replace") as f:
            return f.read()

    def announced():
        with open(pcap, "rb") as f:
            return sorted(common.heard(f.read())[0])

    def late(text):
        if time.time() - begin > LIMIT or machine.poll() is not None:
            fail(text + ": " + text_of_console()[-3000:])
    try:
        while "<html" not in seen["page"].lower():
            late("no page")
            time.sleep(3)
            try:
                seen["page"] = ask(port, "GET", "/")[1]
            except (OSError, http.client.HTTPException):
                pass
        seen["seconds"] = time.time() - begin
        # The start log is written at the end of the start.
        seen["log"] = ""
        while "end of the start" not in seen["log"]:
            late("no start log")
            time.sleep(5)
            seen["log"] = "".join(common.start_logs(disk))
        seen["ssh"] = ssh_answers(ssh)
        # avahi first asks the network whether the name is free, and gives no answer before it has announced it. That can be after the end of the start.
        end = time.time() + 30
        while "gluur" not in announced() and time.time() < end:
            time.sleep(0.2)
        seen["look_up"] = look_up(mdns, "gluur.local", pcap)
        owner = {"name": "owner", "password": SECRET}
        seen["first"] = ask(port, "POST", "/api/setup", owner)[0]
        seen["second"] = ask(port, "POST", "/api/setup", {"name": "stranger", "password": "Another-word-2"})[0]
        seen["login"], _, cookie = ask(port, "POST", "/api/login", owner)
        seen["state"] = ask(port, "GET", "/api/state", cookie=cookie)[1]
        seen["ask"] = {path: ask(port, "GET", path, cookie=cookie)[:2] for path in ("/api/screen", "/api/network", "/api/images")}
        seen["parts"] = common.state(disk, "show_super_stats -h").decode(errors="replace")
        seen["names"] = announced()
    finally:
        machine.kill()
        machine.wait()
        os.remove(disk)
    seen["console"] = text_of_console()
    with open(os.path.join(work, "start.log"), "w") as f:
        f.write(seen["log"])
    return seen


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    seen = start(*sys.argv[1:])
    print("ok    the page is there after %d s (emulated)" % seen["seconds"])
    if seen["first"] >= 300 or seen["login"] >= 300 or seen["second"] < 400:
        fail("first administrator: %(first)d, second: %(second)d, login: %(login)d" % seen)
    print("ok    the first visitor becomes administrator, the second does not")
    if "gluur" not in seen["names"]:
        fail("not announced as gluur.local, only: %s" % seen["names"])
    if None in seen["look_up"].values():
        fail("no answer for gluur.local: %s" % seen["look_up"])
    print("ok    announced as gluur.local")
    if os.path.isdir(sys.argv[2]):
        text = seen["log"] + seen["console"]
        if "Wi-Fi is off" in text or "No Wi-Fi card" in text:
            fail("Wi-Fi: " + "\n".join(line for line in text.splitlines() if "Wi-Fi" in line))
        if "The server connects it" not in text:
            fail("nothing about Wi-Fi in the start log")
        print("ok    the simulated Wi-Fi radio is given to the server")


if __name__ == "__main__":
    main()
