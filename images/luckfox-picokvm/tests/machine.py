# SPDX-License-Identifier: BSD-3-Clause
"""A board with an eMMC and a place for a card, in QEMU, for complete images made with the kernel for tests (VARIANT=vm).

The kernel of the image starts with its own root file system. What is not that of a board: U-Boot, whose choice between the two systems is
made here by the rules that uboot.py tests; the drivers for the storage and the network; and the eMMC, which is an SD card for this
QEMU. Its type is changed in /sys before anything of the image runs. Video, USB and the display are not there.
"""
import http.client
import json
import os
import socket
import ssl
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "nanokvm", "tests"), os.path.join(HERE, "..", "..", "nanokvm"), os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import fit  # noqa: E402
import mark  # noqa: E402
import uboot  # noqa: E402

LIMIT = float(os.environ.get("LIMIT", "150"))
SECRET = "Secret-word-1"
AS_EMMC = "mount -t sysfs sysfs /sys; echo MMC > /dev/kind; mount -o bind /dev/kind /sys/class/block/mmcblk0/device/type; exec /sbin/init"


def fail(text):
    sys.exit("FAIL: " + text)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Machine:
    def __init__(self, work, name, emmc=None, card=None, more=""):
        """emmc and card are files with the content of each, or None. The system starts from the eMMC if there is one."""
        self.emmc, self.card, self.more = emmc, card, more
        self.console, self.monitor = (os.path.join(work, "%s.%s" % (name, n)) for n in ("console", "monitor"))
        self.kernel = os.path.join(work, name + ".zimage")
        self.port, self.ssh, self.qemu, self.cookie = free_port(), free_port(), None, ""
        self.old = ""  # what earlier starts wrote to the console

    @property
    def disk(self):
        return self.emmc or self.card

    def boot_loader(self):
        """Returns the system that starts and why, and changes the mark, as card/uenv.txt does."""
        with open(self.disk, "r+b") as f:
            copies = []
            for sector in mark.FIRST, mark.SECOND:
                f.seek(sector * 512)
                copies.append(f.read(mark.SIZE))
            (system, why), copies = uboot.expected(*copies, "ab")[:2]
            for sector, data in zip((mark.FIRST, mark.SECOND), copies):
                f.seek(sector * 512)
                f.write(data)
            f.seek(common.KERNEL if system == "a" else common.KERNEL_B)
            blob = f.read(16 << 20)
        with open(self.kernel, "wb") as f:
            f.write(fit.nodes(blob[:int.from_bytes(blob[4:8], "big")])["/images/kernel"]["data"])
        return system, why

    def start(self):
        self.system, self.why = self.boot_loader()
        self.old += self.text()
        open(self.console, "w").close()
        words = "root=/dev/mmcblk%dp%d rootwait ro console=ttyAMA0 loglevel=6 panic=10 gluur.system=%s gluur.start=%s %s" % (
            0 if self.emmc else 1, 2 if self.system == "a" else 7, self.system, self.why, self.more)
        if self.emmc:
            words += ' init=/bin/sh -- -c "%s"' % AS_EMMC
        # A card goes into the first place that is free, so each place comes just before its card. Linux counts them by their address.
        def place(n, file=None):
            return ["-device", "sdhci-pci,addr=%d" % (4 + n), "-device", "sd-card,drive=disk%d" % n,
                    "-drive", "id=disk%d,if=none%s" % (n, ",format=raw,file=" + file if file else "")]
        slots = place(0, self.emmc) + place(1, self.card) if self.emmc else place(1, self.card) + ["-device", "sdhci-pci,addr=4"]
        self.qemu = subprocess.Popen(
            os.environ.get("QEMU", "qemu-system-arm").split() +
            ["-M", "virt,highmem=off,gic-version=2", "-cpu", "cortex-a7", "-m", "256", "-display", "none", "-no-reboot", "-serial", "file:" + self.console,
             "-monitor", "unix:%s,server,nowait" % self.monitor, "-kernel", self.kernel, "-append", words] + slots +
            ["-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:%d-:443,hostfwd=tcp:127.0.0.1:%d-:22" % (self.port, self.ssh),
             "-device", "virtio-net-pci,netdev=n,romfile="], stdin=subprocess.DEVNULL)

    def text(self):
        if not os.path.exists(self.console):
            return ""
        with open(self.console, errors="replace") as f:
            return f.read()

    def late(self, since, text, limit=LIMIT):
        if time.time() - since > limit:
            fail("%s after %d s: %s" % (text, limit, self.text()[-3000:]))

    def tell(self, command):
        """One command for QEMU"""
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(self.monitor)
            s.settimeout(10)
            got = b""
            for after in command, None:
                while not got.endswith(b"(qemu) "):
                    got += s.recv(4096)
                if after:
                    got = b""
                    s.sendall(after.encode() + b"\n")
            return got.decode(errors="replace")

    def ask(self, method, path, body=None, headers=None):
        """(status, answer), or (0, "") if there is no answer"""
        tls = ssl.create_default_context()
        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
        c = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=30, context=tls)
        host = "127.0.0.1:%d" % self.port
        raw = isinstance(body, bytes)
        headers = dict({"Host": host, "Origin": "https://" + host, "Cookie": self.cookie, "Content-Type": "application/octet-stream" if raw else "application/json"},
                       **headers or {})
        try:
            c.request(method, path, body if raw or body is None else json.dumps(body), headers)
            r = c.getresponse()
            text = r.read().decode(errors="replace")
            if r.getheader("Set-Cookie"):
                self.cookie = r.getheader("Set-Cookie").split(";")[0]
            return r.status, json.loads(text) if "json" in (r.getheader("Content-Type") or "") else text
        except (OSError, http.client.HTTPException):
            return 0, ""
        finally:
            c.close()

    def good(self, method, path, body=None, headers=None):
        status, answer = self.ask(method, path, body, headers)
        if not 200 <= status < 300:
            fail("%s %s: %s %s" % (method, path, status, answer))
        return answer

    def page(self):
        """Waits for the page. Returns the seconds."""
        begin = time.time()
        while "<html" not in str(self.ask("GET", "/")[1]).lower():
            self.late(begin, "no page")
            if self.qemu.poll() is not None:
                fail("QEMU ended: " + self.text()[-3000:])
            time.sleep(1)
        return time.time() - begin

    def login(self, first=False):
        self.cookie = ""
        self.good("POST", "/api/setup" if first else "/api/login", {"name": "owner", "password": SECRET})
        if first:
            self.good("POST", "/api/login", {"name": "owner", "password": SECRET})

    def restarts(self, limit=60):
        """Waits until the system restarts by itself, and starts it again."""
        begin = time.time()
        while self.qemu.poll() is None:
            self.late(begin, "no restart", limit)
            time.sleep(0.5)
        self.start()
        self.page()

    def put_in(self, name, data):
        """Uploads an image for the virtual drive."""
        self.good("POST", "/api/images", {"name": name, "size": len(data), "stamp": 1})
        self.good("PUT", "/api/images/" + name, data, {"Upload-Offset": "0"})

    def images(self):
        return sorted(i["name"] for i in self.good("GET", "/api/images")["images"])

    def card_is(self, slot, limit=40):
        begin = time.time()
        while True:
            now = self.good("GET", "/api/card")
            if now.get("slot") == slot:
                return now
            self.late(begin, "the card is not %s: %s" % (slot, now), limit)
            time.sleep(1)

    def off(self):
        if self.qemu and self.qemu.poll() is None:
            self.qemu.kill()
        if self.qemu:
            self.qemu.wait()
