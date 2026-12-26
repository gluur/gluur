#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Starts an image in QEMU, from an emulated SD card, and looks at the result.

    images/nanokvm/tests/qemu.py IMAGE KEY KERNEL WORK

The settings on the configuration partition are imported by standin-gluur, which
only the test cards get. PROGRAM=FILE takes the real program of the server, for
riscv64, in its place. One part of the test uses the image as it is, without.

If the image has the Rust server, that is tested instead of the Go server: its own
import, the network that it manages, and what happens when it does not start. It
finds no hardware here, and the system takes it for a Cube.

The last part cuts the power: QEMU writes down every sector that goes to the
card during a first start, and cards are made that got only the first N of them.

IMAGE was built with KEY.pub as authorized_keys and no flags. KERNEL holds the
unpacked packages linux-lts and busybox-static of Alpine for riscv64. The kernel
of the board does not run in QEMU, and the busybox in its ramdisk uses vector
instructions of the chip that QEMU does not know. So the ramdisk is the one in
the image's boot.sd with its own init script, but with Alpine's busybox, and the
drivers of the other kernel are loaded first. WORK is a directory for the disk
copies.

Needs qemu-system-riscv64, ssh, openssl, mtools, fsck.fat and e2fsprogs.
"""
import gzip
import hashlib
import http.client
import json
import os
import random
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib"))
import cpio  # noqa: E402
import fit  # noqa: E402

os.environ["PATH"] += ":/usr/sbin:/sbin"
MB = 1 << 20
GB = 1 << 30
CONFIG, SYSTEM, SYSTEM_END = 65536, 98304, 2080 << 11  # first sectors
MODULES = ("sdhci-pci", "mmc_block", "ext4", "vfat", "nls_cp437", "nls_ascii", "nls_utf8", "exfat", "configfs",
           "virtio_pci", "virtio_net", "af_packet", "libcomposite", "tun", "nf_tables", "nft_compat", "xt_state",
           "xt_tcpudp", "nf_conntrack", "crc32c")
ROOM = 2 << 30  # what the disk copies can take
image, key, kernel, work = map(os.path.abspath, sys.argv[1:5])
with open(image + ".manifest.txt") as f:
    RUST = "  server/gluur\n" in f.read()


def fail(text):
    sys.exit("FAIL: " + text)


BEGIN = LAST = time.time()
spent = {"start": [], "switch off": []}


def ok(text):
    global LAST
    now = time.time()
    print("ok: %s [%d s]" % (text, now - LAST), flush=True)
    LAST = now


def archive(files):
    out = b""
    for i, (name, mode, data) in enumerate(files + [("TRAILER!!!", 0, b"")], 1):
        n = name.encode() + b"\0"
        head = b"070701" + b"".join(b"%08x" % v for v in (i, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(n), 0))
        out += (head + n).ljust(len(head + n) + 3 & ~3, b"\0") + data.ljust(len(data) + 3 & ~3, b"\0")
    return out


def room():
    free = shutil.disk_usage(work).free
    if free < ROOM:
        fail("only %d MB free in %s" % (free >> 20, work))


def ramdisk():
    with open(image, "rb") as f:
        f.seek(512)
        p1 = f.read(65535 * 512)
    path = os.path.join(work, "p1")
    with open(path, "wb") as f:
        f.write(p1)
    boot = subprocess.run(["mtype", "-i", path, "::boot.sd"], check=True, stdout=subprocess.PIPE).stdout
    tree = fit.nodes(boot)
    original = tree["/images/ramdisk-1"]["data"]
    release, = os.listdir(os.path.join(kernel, "lib/modules"))
    base = os.path.join(kernel, "lib/modules", release)
    needs = {}
    for line in open(os.path.join(base, "modules.dep")):
        name, _, rest = line.partition(":")
        needs[name] = rest.split()
    order = []
    for wanted in MODULES:
        for name in needs:
            if os.path.basename(name).split(".")[0].replace("_", "-") == wanted.replace("_", "-"):
                for m in needs[name][::-1] + [name]:
                    if m not in order:
                        order.append(m)
    files, script = [("drivers", 0o40755, b"")], "#!/busybox sh\n"
    for m in order:
        data = open(os.path.join(base, m), "rb").read()
        short = "drivers/" + os.path.basename(m).removesuffix(".gz")
        files.append((short, 0o100644, gzip.decompress(data) if m.endswith(".gz") else data))
        script += "/busybox insmod /%s\n" % short
    script += """/busybox mount -t devtmpfs devtmpfs /dev
i=0
while [ ! -e /dev/mmcblk0p2 ] && [ $i -lt 30 ]; do /busybox sleep 1; i=$((i + 1)); done
/busybox umount /dev
exec /busybox sh /init.board
"""
    init = cpio.read(gzip.decompress(original))["init"]
    with open(os.path.join(kernel, "bin/busybox.static"), "rb") as f:
        files.append(("busybox", 0o100755, f.read()))
    files += [("init", 0o100755, script.encode()), ("init.board", 0o100755, init)]
    path = os.path.join(work, "ramdisk")
    with open(path, "wb") as f:
        f.write(original.ljust(len(original) + 3 & ~3, b"\0") + gzip.compress(archive(files), 1))
    return path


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


class Machine:
    def __init__(self, disk, name, log=None, cable=None):
        """cable: how the second network card is connected to that of another machine."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.web = s.getsockname()[1]
        self.name = name
        self.console = os.path.join(work, name + ".console")
        self.known = os.path.join(work, name + ".known")
        self.started, self.waited = time.time(), False
        drive = "driver=raw,file.driver=file,file.filename=" + disk
        if log:
            drive = "driver=blklogwrites,file.%s,log-super-update-interval=1,log.driver=file,log.filename=%s" % (drive.replace(",file.", ",file.file."), log)
        qemu = os.environ.get("QEMU", "qemu-system-riscv64").split()
        self.process = subprocess.Popen(
            qemu + ["-M", "virt", "-cpu", "thead-c906", "-m", "512", "-smp", "1", "-display", "none", "-monitor", "none",
                    "-serial", "file:" + self.console, "-kernel", linux,
                    "-initrd", rd, "-append", "root=/dev/mmcblk0p2 rootwait rw console=ttyS0,115200 earlycon=sbi loglevel=6",
                    "-device", "sdhci-pci", "-device", "sd-card,drive=card",
                    "-drive", "id=card,if=none," + drive,
                    "-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:%d-:22,hostfwd=tcp:127.0.0.1:%d-:%d" % (self.port, self.web, 443 if RUST else 80),
                    "-device", "virtio-net-pci,netdev=n,romfile=",
                    "-object", "filter-dump,id=d,netdev=n,file=" + os.path.join(work, name + ".pcap")] +
            (["-netdev", "socket,id=c," + cable, "-device", "virtio-net-pci,netdev=c,romfile=,mac=52:54:00:00:77:%02x" % (1 if "listen" in cable else 2)]
             if cable else []), stdin=subprocess.DEVNULL)

    def ssh(self, command, identity=key, timeout=120):
        return subprocess.run(["ssh", "-F", "none", "-i", identity, "-p", str(self.port), "-o", "IdentitiesOnly=yes",
                               "-o", "IdentityAgent=none", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + self.known,
                               "root@127.0.0.1", command], text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def tail(self):
        return open(self.console, errors="replace").read()[-4000:]

    def answer(self):
        """What the web server says to an old request. The Rust server speaks TLS, so it says that it does not understand."""
        try:
            with socket.create_connection(("127.0.0.1", self.web), 10) as s:
                s.sendall(b"GET / HTTP/1.0\r\n\r\n")
                return s.recv(100)
        except OSError:
            return b""

    def announced(self):
        """What a computer on the same network hears: names with their addresses from mDNS, and the names that a router gets with DHCP."""
        with open(os.path.join(work, self.name + ".pcap"), "rb") as f:
            return heard(f.read())

    def wait(self, limit=600, server=True):
        """Until the start is finished, which the start log knows, and until the Rust server answers."""
        begin, silent, tries = time.time(), 0, []
        end = begin + limit
        if self.waited:
            self.started = begin
        self.waited = True
        while time.time() < end:
            if shutil.disk_usage(work).free < 1 << 30:
                self.process.kill()
                fail("the disk copies take too much room")
            if self.process.poll() is not None:
                fail("QEMU ended: " + self.tail())
            try:
                r = self.ssh("test -e /run/gluur/started && ! pidof resize2fs parted > /dev/null && echo up", timeout=30)
                tries.append("%d s: %d %s" % (time.time() - begin, r.returncode, " ".join(r.stderr.split())[-100:]))
                if r.stdout.strip() == "up" and (not RUST or not server or self.answer()):
                    spent["start"].append(time.time() - begin)
                    took = round(time.time() - self.started)
                    if took > 60:
                        print("    slow: %s took %d s; %d questions over SSH got no answer in time; the system says %s" % (
                            self.name, took, silent, self.run("cat /proc/uptime; grep -h 'end of the start' /boot/log/* | tail -1").replace("\n", ", ")),
                              flush=True)
                        with open(os.path.join(work, self.name + ".slow"), "w") as out:
                            out.write("\n".join(tries) + "\n" + self.run("logread; ip neigh; ip addr"))
                    return took
            except subprocess.TimeoutExpired:
                silent += 1
            time.sleep(2)
        fail("does not come up: " + self.tail())

    def run(self, command):
        r = self.ssh(command)
        if r.returncode:
            fail("%s: %s%s" % (command, r.stdout, r.stderr))
        return r.stdout

    def off(self):
        begin = time.time()
        self.ssh("sync; poweroff")
        try:
            self.process.wait(120)
            spent["switch off"].append(time.time() - begin)
        except subprocess.TimeoutExpired:
            self.process.kill()
            fail("does not switch off: " + self.tail())


def card(name, size, board=b""):
    """A new card with the image on it. QEMU wants a power of two."""
    path = os.path.join(work, name)
    subprocess.run(["cp", "--sparse=always", image, path], check=True)
    os.truncate(path, size)
    if board:
        edit(path, "/etc/conf.d/gluur", lambda text: text.replace(b"\ngluur_board=\n", b"\ngluur_board=%s\n" % board), "0100644")
    return path


def edit(disk, path, change, mode):
    """Changes one file of the system on a card."""
    place = "%s?offset=%d" % (disk, SYSTEM * 512)
    old = subprocess.run(["debugfs", "-R", "cat " + path, place], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    new, script = os.path.join(work, "new"), os.path.join(work, "script")
    with open(new, "wb") as f:
        f.write(change(old))
    with open(script, "w") as f:
        f.write("rm %s\nwrite %s %s\nsif %s mode %s\nsif %s uid 0\nsif %s gid 0\n" % (path, new, path, path, mode, path, path))
    subprocess.run(["debugfs", "-w", "-f", script, place], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def write_image(disk):
    """The image over a used card, as dd does it."""
    with open(disk, "r+b") as old, open(image, "rb") as new:
        shutil.copyfileobj(new, old, MB)


def table(disk):
    with open(disk, "rb") as f:
        mbr = f.read(512)
    return [struct.unpack_from("<II", mbr, 446 + 16 * i + 8) for i in range(4)]


def digest(disk, start, count):
    """Of a sparse area: only the data in it is read."""
    total, end = hashlib.sha256(), start + count
    with open(disk, "rb") as f:
        pos = start
        while pos < end:
            try:
                pos = os.lseek(f.fileno(), pos, os.SEEK_DATA)
            except OSError:
                break
            if pos >= end:
                break
            pos -= pos % MB
            f.seek(pos)
            block = f.read(MB)
            if block.count(0) != len(block):
                total.update(b"%d:" % pos + block)
            pos += MB
    return total.hexdigest()


def file_systems(disk, fat=True):
    """Checks them. After a power cut the FAT one may have a mark that says so."""
    parts = table(disk)
    logs = texts = None
    for number, (start, count) in enumerate(parts, 1):
        if not count:
            continue
        path = os.path.join(work, "part")
        subprocess.run(["dd", "if=" + disk, "of=" + path, "bs=1M", "iflag=skip_bytes,count_bytes", "conv=sparse",
                        "status=none", "skip=%d" % (start * 512), "count=%d" % (count * 512)], check=True)
        if number == 3:
            r = subprocess.run(["fsck.fat", "-n", path], text=True, stdout=subprocess.PIPE)
        elif number == 1:
            r = subprocess.run(["fsck.fat", "-n", path], text=True, stdout=subprocess.PIPE)
            logs = subprocess.run(["mdir", "-b", "-i", path, "::log"], text=True, stdout=subprocess.PIPE).stdout.split()
            texts = [subprocess.run(["mtype", "-i", path, name], text=True, stdout=subprocess.PIPE).stdout for name in logs]
        else:
            os.truncate(path, count * 512)
            r = subprocess.run(["e2fsck", "-fn", path], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode and (fat or number not in (1, 3)):
            fail("partition %d is damaged: %s" % (number, r.stdout))
        os.remove(path)
    return logs, texts


room()
rd = ramdisk()
linux = os.path.join(work, "linux")  # QEMU does not unpack it
with gzip.open(os.path.join(kernel, "boot/vmlinuz-lts")) as f, open(linux, "wb") as out:
    shutil.copyfileobj(f, out)



def fact(machine):
    """What the system says about the card."""
    text = machine.run("""
        echo "size $(df -m / | awk 'NR == 2 {print $2}')"
        echo "data $(awk '$2 == "/data" {print $1, $3, $4}' /proc/mounts)"
        echo "room $(df -m /data | awk 'NR == 2 {print $2}')"
        echo "note $(ls /var/lib/gluur/new-data 2> /dev/null)"
        echo "name $(ls /dev/mmcblk0p3 /dev/mmcblk0p4 2> /dev/null | tr '\\n' ' ')$(grep /run/gluur- /proc/mounts)"
        echo "server $(%s)"
        echo "settings $(cat /run/rc.log /run/openrc/rc.log 2> /dev/null | sed -n 's,.*settings: ,,p' | tr '\\n' ';')"
        echo "said $(logread | sed -n 's,.* /data: ,,p' | tr '\\n' ';')"
    """ % ("pgrep -f '^/usr/bin/gluur role (web|net) ' | wc -l | sed 's/^2$/1/'" if RUST else "pidof NanoKVM-Server | wc -w"))
    return dict(line.split(" ", 1) for line in text.splitlines())


def check_data(f, name, room):
    """/data is there as it should be."""
    if not f["data"].startswith("/dev/mmcblk0p4 ext4 rw,") or not {"nosuid", "nodev", "noexec"} <= set(f["data"].split()[2].split(",")):
        fail("%s: /data: %s" % (name, f))
    if f["note"] or f["name"] or f["server"] != "1":
        fail("%s: %s" % (name, f))
    if not 1900 < int(f["size"]) < 2048 or not room * 0.95 - 64 < int(f["room"]) < room:
        fail("%s: sizes: %s" % (name, f))


def writes():
    """(sector, bytes) of every write, in order: the log of dm-log-writes."""
    with open(log, "rb") as f:
        head = f.read(4096)
        magic, version, entries, unit = struct.unpack_from("<QQQI", head)
        if magic != 0x6a736677736872:
            fail("log of the writes")
        f.seek(unit)
        for _ in range(entries):
            sector, count, flags, length = struct.unpack_from("<QQQQ", f.read(unit))
            if flags & 4:
                continue
            yield sector, f.read(count * unit) if count else b""


# --- files on the configuration partition
SECRET = "Secret-word-1"
TOML = b"""# made in a test
[admin]
name = "owner"
password = "%s"

[ssh]
enabled = true

[device]
hostname = "kvm-1"

[wifi]
name = "my net"
password = "%s"
""" % (SECRET.encode(), SECRET.encode())
pem = os.path.join(work, "pem")
subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "9000",
                "-subj", "/CN=kvm-1", "-addext", "subjectAltName=DNS:kvm-1", "-keyout", pem + ".key", "-out", pem + ".crt"],
               check=True, stderr=subprocess.DEVNULL)
with open(pem + ".key", "rb") as f, open(pem + ".crt", "rb") as g:
    TLS, CERT = f.read(), g.read()
second = os.path.join(work, "second")
subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", second], check=True)
with open(second + ".pub", "rb") as f:
    KEYS = f.read()
program = os.environ.get("PROGRAM") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "standin-gluur")
print("    settings are imported by " + ("the server in the image" if RUST else program))


def fat(disk):
    return "%s@@%d" % (disk, CONFIG * 512)


def put(disk, name, data):
    path = os.path.join(work, "file")
    with open(path, "wb") as f:
        f.write(data)
    subprocess.run(["mcopy", "-o", "-i", fat(disk), path, "::" + name], check=True)


def get(disk, name):
    return subprocess.run(["mtype", "-i", fat(disk), "::" + name], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout


def on_card(disk):
    names = subprocess.run(["mdir", "-b", "-i", fat(disk), "::"], text=True, check=True, stdout=subprocess.PIPE).stdout
    return {n.removeprefix("::/").rstrip("/").lower() for n in names.splitlines()}


def windows(data):
    """As an old editor on Windows writes it."""
    return b"\xef\xbb\xbf" + data.replace(b"\n", b"\r\n")


def add_program(disk):
    if not RUST:
        with open(program, "rb") as f:
            data = f.read()
        edit(disk, "/usr/bin/gluur", lambda old: data, "0100755")


class Browser:
    """Logs in at the Rust server and asks it things."""

    def __init__(self, m):
        self.port, self.cookie = m.web, ""
        self.tls = ssl.create_default_context()
        self.tls.check_hostname = False
        self.tls.verify_mode = ssl.CERT_NONE

    def ask(self, method, path, body=None, timeout=60):
        c = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=timeout, context=self.tls)
        host = "127.0.0.1:%d" % self.port
        c.request(method, path, json.dumps(body) if body is not None else None,
                  {"Origin": "https://" + host, "Content-Type": "application/json", "Cookie": self.cookie})
        r = c.getresponse()
        text = r.read().decode()
        self.cookie = (r.getheader("Set-Cookie") or self.cookie).split(";")[0]
        self.certificate = c.sock.getpeercert(True) if c.sock else None
        c.close()
        return r.status, text


def log_in(m, name):
    b = Browser(m)
    status, text = b.ask("POST", "/api/login", {"name": "owner", "password": SECRET})
    if status >= 300:
        fail("%s: the administrator cannot log in: %d %s" % (name, status, text))
    return b


def first_visitor(m, name="stranger", password="Another-word-2"):
    """What the page does when somebody wants to become the first administrator."""
    return Browser(m).ask("POST", "/api/setup", {"name": name, "password": password})


def needs_setup(m):
    return json.loads(Browser(m).ask("GET", "/api/state")[1])["setup"]


def closed(m):
    """Why nobody can make the first administrator, or None."""
    return json.loads(Browser(m).ask("GET", "/api/state")[1])["card"]


class Stranger(threading.Thread):
    """Tries to become the first administrator all the time, from before the server is there."""

    def __init__(self, m):
        super().__init__(daemon=True)
        self.m, self.ended, self.refused, self.success = m, False, 0, None
        self.start()

    def run(self):
        while not self.ended and not self.success:
            try:
                # Before the server is there, QEMU takes the connection and nobody answers.
                state = json.loads(Browser(self.m).ask("GET", "/api/state", timeout=2)[1])
                status, text = first_visitor(self.m)
                if status < 300 or state["setup"] and not state["card"]:
                    self.success = "%s, %d %s" % (state, status, text)
                elif status < 500:
                    self.refused += 1
            except (OSError, ValueError, http.client.HTTPException):
                pass
            time.sleep(0.2)

    def stop(self, name):
        time.sleep(5)
        self.ended = True
        self.join(90)
        if self.is_alive() or self.success or not self.refused:
            fail("%s: a stranger became administrator, or never reached the server: %s, refused %d times" % (name, self.success, self.refused))
        return self.refused


def check_imported(m, name):
    """What TOML, KEYS and the certificate ask for. How the server keeps it is its own matter."""
    text = m.run("""cd /var/lib/gluur/state || exit 1
        hostname; cat system/ssh system/hostname
        echo "secrets in $([ "$(grep -rlF '%s' . | wc -l)" -gt 0 ] && echo state) $(grep -rlF '%s' . | wc -l)"
        ls /etc/kvm/ssh_stop imported 2> /dev/null; find . -name '*.import'
        cat /root/.ssh/authorized_keys""" % (SECRET, TLS.decode().splitlines()[1]))
    # If the image has a key, that comes after it.
    if not text.startswith("kvm-1\non\nkvm-1\nsecrets in state 1\n" + KEYS.decode()):
        fail("%s: imported: %s" % (name, text))
    r = m.ssh("true", identity=second)
    if r.returncode:
        fail("%s: the new key cannot log in: %s" % (name, r.stderr))
    if RUST:
        log_in(m, name)
        if first_visitor(m)[0] < 400:
            fail("%s: the first visitor becomes administrator although the card has one" % name)
        if ssl.get_server_certificate(("127.0.0.1", m.web)).split() != CERT.decode().split():
            fail("%s: the server has another certificate" % name)


def check_card(disk, name):
    left = on_card(disk)
    if left - {"readme.txt", "gluur.toml.example", "result.txt", "system volume information"}:
        fail("%s: on the card: %s" % (name, left))


def without_ssh(disk, name):
    """A start that nobody can log in to. Until the web server is there, and some more; then the power goes."""
    m = Machine(disk, name)
    end = time.time() + 300
    answer = b""
    while not answer:
        if time.time() > end:
            fail("%s: no web server: %s" % (name, m.tail()))
        time.sleep(3)
        answer = m.answer()
    time.sleep(20)
    try:
        with socket.create_connection(("127.0.0.1", m.port), 10) as s:
            banner = s.recv(100)
    except OSError:
        banner = b""
    m.process.kill()
    m.process.wait()
    if banner:
        fail("%s: SSH answers: %s" % (name, banner))


# --- what every owner does: write the image, change nothing, switch on, open the page. Only from outside, without SSH.
def owner_finds_page(m, name, limit=600):
    begin, seen = time.time(), {}
    while "gluur" not in seen:
        if time.time() - begin > limit:
            fail("%s: no gluur.local: %s" % (name, m.tail()))
        time.sleep(3)
        seen, router = m.announced()
    if seen["gluur"] != {"10.0.2.15"} or not [r for r in router if r.startswith("gluur")]:
        fail("%s: names %s, for the router %s" % (name, seen, router))
    named = round(time.time() - begin)
    while True:
        try:
            if RUST:
                c = http.client.HTTPSConnection("127.0.0.1", m.web, timeout=20, context=Browser(m).tls)
            else:
                c = http.client.HTTPConnection("127.0.0.1", m.web, timeout=20)
            c.request("GET", "/", headers={"Host": "gluur.local"})
            r = c.getresponse()
            page, status = r.read().decode(errors="replace"), r.status
            certificate = c.sock.getpeercert(True) if RUST and c.sock else None
            c.close()
            break
        except (OSError, http.client.HTTPException) as e:
            if time.time() - begin > limit:
                fail("%s: no page: %s" % (name, e))
            time.sleep(3)
    if status != 200 or "<html" not in page.lower() and "<!doctype html" not in page.lower():
        fail("%s: the page: %d %s" % (name, status, page[:200]))
    print("    %s: gluur.local after %d s, the page after %d s (emulated)" % (name, named, time.time() - begin), flush=True)
    return certificate


disk = card("owner", 4 * GB)
partition3 = digest(disk, CONFIG * 512, 16 * MB)
if on_card(disk) != {"readme.txt", "gluur.toml.example"}:
    fail("files on a fresh card: %s" % on_card(disk))
certificates = []
for name in "first start", "second start", "third start":
    m = Machine(disk, "owner-" + name.split()[0])
    certificates.append(owner_finds_page(m, name))
    time.sleep(90 if name == "first start" else 20)
    m.process.kill()  # the owner pulls the plug
    m.process.wait()
if certificates[0] != certificates[1] or certificates[1] != certificates[2]:
    fail("another certificate after a start")
if digest(disk, CONFIG * 512, 16 * MB) != partition3:
    fail("the starts write to the configuration partition: %s" % on_card(disk))
os.remove(disk)
ok("no file changed on the card: gluur.local and the page are there, also after pulling the plug")

# --- two devices on one network
disks = [card("one", 4 * GB), card("two", 4 * GB)]


def pair(first, second):
    """Both on one cable. The one that listens has to be there first."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    machines = [None, None]
    for i, how in (first, "listen"), (second, "connect"):
        machines[i] = Machine(disks[i], "pair%d-%s" % (i, how), cable="%s=127.0.0.1:%d" % (how, port))
        time.sleep(2)
    for m in machines:
        m.wait()
    for i in first, second:
        machines[i].run("ip link set eth1 up; ip addr add 192.168.77.%d/24 dev eth1" % (i + 1))
        time.sleep(10)
    return machines


def names(machines):
    return [m.run("cat /run/gluur-mdns-name").strip() for m in machines]


machines = pair(0, 1)
time.sleep(100)
got = names(machines)
if sorted(got) != ["gluur", "gluur-2"]:
    fail("two devices on one network are called %s" % got)
stored = [m.run("cat /var/lib/gluur/mdns-name").strip() for m in machines]
for i in 0, 1:
    # The other one is asked over the cable between them.
    other = 1 - i
    text = machines[i].run("ping -c 2 192.168.77.%d > /dev/null && nslookup -port=5353 -type=a %s.local 192.168.77.%d; nslookup -port=5353 -type=a %s.local 192.168.77.%d || :" % (
        other + 1, got[other], other + 1, got[i], other + 1))
    if text.count("192.168.77.%d\n" % (other + 1)) < 1 or "Name:\t%s.local" % got[other] not in text or "Name:\t%s.local" % got[i] in text:
        fail("device %d asks device %d: %s" % (i, other, text))
for m in machines:
    m.off()
print("    names: %s, stored: %s" % (got, stored))
if sorted(stored) != ["gluur", "gluur-2"]:
    # Each had its name before they met. The second one gives way each time.
    print("    note: they met after they had stored their names")
machines = pair(1, 0)  # the other one starts first
time.sleep(30)
again = names(machines)
if sorted(again) != ["gluur", "gluur-2"] or stored == got and again != got:
    fail("after another start they are called %s, before %s" % (again, got))
for m in machines:
    m.off()
for disk in disks:
    os.remove(disk)
ok("two devices on one network have different names, %s" % ("and keep them" if again == got else "but they changed places"))

# --- first starts on cards of all sizes
start_log = ""
for size in 4, 8, 64:
    name = "card%d" % size
    disk = card(name, size * GB)
    m = Machine(disk, name)
    seconds = m.wait()
    f = fact(m)
    count = (size * GB // 512 - SYSTEM_END) // 2048 * 2048
    check_data(f, name, count >> 11)
    if table(disk)[1:] != [(SYSTEM, SYSTEM_END - SYSTEM), (CONFIG, 32768), (SYSTEM_END, count)]:
        fail("%s: partitions: %s" % (name, table(disk)))
    print("    %d GB: system %s MB, /data %s MB, start %d s (emulated); %s" % (size, f["size"], f["room"], seconds, f["said"]))
    if size == 4:
        state = dict(line.split(" ", 1) for line in m.run("""
            echo "root $(mountpoint -d /) $(cat /sys/class/block/mmcblk0p2/dev)"
            echo "shadow $(grep ^root /etc/shadow)"
            echo "weblogin $(ls /etc/kvm/pwd 2> /dev/null)"
            echo "kvm $(pidof kvm_system | wc -w)"
            echo "helper $(/kvmapp/kvm_system/kvm_system --migrate > /dev/null 2>&1; echo $?)"
        """).splitlines())
        if len(set(state["root"].split())) != 1 or not state["shadow"].startswith("root:*:") or state["weblogin"] or \
                state["helper"] != "0" or state["kvm"] != ("0" if RUST else "1"):
            fail("system: %s" % state)
        other = os.path.join(work, "other")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True)
        r = m.ssh("true", identity=other)
        if r.returncode == 0 or "Permission denied" not in r.stderr:
            fail("another key can log in: " + r.stderr)
        first_keys = m.run("cat /etc/ssh/ssh_host_*.pub")
        status = m.run("rc-status -a; rc-status --crashed || :")
        stopped = re.findall(r"^ (\S+) +\[ +(?:stopped|crashed) ", status, re.M)
        if set(stopped) - {"savecache", "killprocs", "mount-ro"}:
            fail("services: " + status)
        # What the Go server does with /data, and what must not work
        m.run("""
            echo 'of the owner' > /data/file
            printf '#!/bin/sh\\necho ran\\n' > /data/program && chmod 755 /data/program
            ! /data/program 2> /dev/null || exit 1
            mount -o remount,ro /data && ! touch /data/x 2> /dev/null && mount -o remount,rw /data || exit 2
            grep ' /data ' /proc/mounts | grep nosuid | grep nodev | grep -q noexec || exit 3
            /etc/init.d/gluur-data restart > /dev/null 2>&1; sleep %d; cat /data/file > /dev/null || exit 4
            [ ! -e /dev/mmcblk0p3 ] && [ ! -e /dev/mmcblk0p4 ] || exit 5
        """ % (20 if RUST else 0))
        m.ssh("reboot")
        time.sleep(20)
        m.wait()
        f = fact(m)
        check_data(f, "second start", count >> 11)
        if m.run("cat /etc/ssh/ssh_host_*.pub") != first_keys or m.run("cat /data/file") != "of the owner\n":
            fail("the second start differs")
        if "making" in f["said"] or "formatting" in f["said"]:
            fail("second start: " + f["said"])
    elif m.run("cat /etc/ssh/ssh_host_*.pub") == first_keys:
        fail("two cards have the same host keys")
    m.off()
    logs, texts = file_systems(disk)
    if len(logs) != (2 if size == 4 else 1):
        fail("start logs: %s" % logs)
    for text in texts:
        for part in ("######## end of the start", "== services", "Ethernet",
                     "Loading the video modules", "Setting up the board", "/data: "):
            if part not in text:
                fail("the start log lacks %r" % part)
        if "inet 10.0.2.15" not in text and not RUST:
            fail("no address in the start log")
    if "growing the system" not in texts[0] or "growing" in "".join(texts[1:]):
        fail("the system has to grow at the first start only")
    if re.search(r"PRIVATE|ssh-ed25519 AAAA", "".join(texts)):
        fail("a key in the start log")
    if size == 4:
        with open(os.path.join(work, "start-log.txt"), "w") as out:
            out.write(texts[0])
        keep = disk
    else:
        os.remove(disk)
ok("cards of 4, 8 and 64 GB: /data on the rest of the card, not run from, not shown; same after a restart")

# --- /data that cannot be used
two = card("small", 2 * GB)
m = Machine(two, "small")
m.wait()
f = fact(m)
if f["data"] or "too small" not in f["said"] or f["server"] != "1" or table(two)[3] != (0, 0) or int(f["size"]) < 1800:
    fail("card of 2 GB: %s" % f)
if m.ssh("touch /data/x").returncode == 0:
    fail("without the partition /data can be written")
print("    2 GB: " + f["said"])
m.off()
file_systems(two)
os.remove(two)

used = os.path.join(work, "used")
subprocess.run(["cp", "--sparse=always", keep, used], check=True)
write_image(used)
if table(used)[3] != (0, 0):
    fail("the image has a partition 4")
if not RUST:
    put(used, "gluur.toml", TOML)
m = Machine(used, "used")
m.wait()
f = fact(m)
check_data(f, "used card", (4 * GB // 512 - SYSTEM_END) >> 11)
if m.run("cat /data/file") != "of the owner\n" or "kept" not in f["said"]:
    fail("a new image loses /data: %s" % f)
if not RUST and "cannot import" not in f["settings"] or m.run("hostname").startswith("kvm-1"):
    fail("settings without the program: %s" % f)
print("    new image on a used card: " + f["said"])
m.off()
if not RUST and (get(used, "gluur.toml") != TOML or b"cannot import settings" not in get(used, "result.txt")):
    fail("the server cannot import settings, and the files were changed")
if SECRET in "".join(file_systems(used)[1]):
    fail("a password in the start log")

for what in "damaged", "foreign":
    with open(used, "r+b") as f:
        f.seek(SYSTEM_END * 512)
        if what == "damaged":
            f.write(b"\x5a" * (64 << 10))  # superblock and what follows
        else:
            f.write(b"\xeb\x76\x90EXFAT   " + bytes((64 << 10) - 11))
    before = digest(used, SYSTEM_END * 512, 4 * GB - SYSTEM_END * 512)
    m = Machine(used, what)
    m.wait()
    f = fact(m)
    if f["data"] or "NOT USED" not in f["said"] or f["server"] != "1":
        fail("%s: %s" % (what, f))
    m.off()
    if digest(used, SYSTEM_END * 512, 4 * GB - SYSTEM_END * 512) != before:
        fail("%s: partition 4 was written to" % what)
print("    damaged: " + f["said"])
m = Machine(used, "erase")
m.wait()
if RUST:
    if m.ssh("/usr/lib/gluur/data erase").returncode == 0:
        fail("/data is erased while the server uses it")
    m.run("rc-service gluur stop > /dev/null 2>&1")
m.run("/usr/lib/gluur/data erase")
if RUST:
    m.run("rc-service gluur start > /dev/null 2>&1; sleep 15")
check_data(fact(m), "erase", (4 * GB // 512 - SYSTEM_END) >> 11)
m.off()
os.remove(used)
os.remove(keep)
lost = card("lost", 4 * GB)
with open(lost, "r+b") as f:
    f.seek(446 + 32)
    f.write(bytes(16))
m = Machine(lost, "lost")
m.wait()
f = fact(m)
if f["data"] or "partition 3 is missing" not in f["said"] or "no configuration partition" not in f["settings"] or f["server"] != "1":
    fail("no partition 3: %s" % f)
m.off()
os.remove(lost)
ok("the system runs without /data: card too small, partition damaged or not ours; and a new image keeps the old data")

# --- settings. This card is not made with a key: SSH is off.
disk = card("settings", 4 * GB)
subprocess.run(["mdel", "-i", disk + "@@512", "::authorized_keys"], check=True)
add_program(disk)
without_ssh(disk, "no-key")
if on_card(disk) != {"readme.txt", "gluur.toml.example"}:
    fail("a start without settings writes to the card: %s" % on_card(disk))

# Files as Windows makes them
subprocess.run(["mmd", "-i", fat(disk), "::System Volume Information"], check=True)
put(disk, "GLUUR.TOML", windows(TOML))
put(disk, "authorized_keys", windows(KEYS))
put(disk, "TLS.CRT", windows(CERT))
put(disk, "TLS.KEY", windows(TLS))
built_in, key = key, second  # from here on, the only one that can log in
Machine.ssh.__defaults__ = (second,) + Machine.ssh.__defaults__[1:]
m = Machine(disk, "windows")
m.wait()
f = fact(m)
check_data(f, "settings", (4 * GB // 512 - SYSTEM_END) >> 11)
check_imported(m, "Windows files")
if m.ssh("true", identity=built_in).returncode == 0:
    fail("a key that is not in the image can log in")
r = subprocess.run(["ssh", "-F", "none", "-p", str(m.port), "-o", "BatchMode=yes", "-o", "PubkeyAuthentication=no", "-o", "StrictHostKeyChecking=no",
                    "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1", "true"], text=True, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
if "Permission denied (publickey)" not in r.stderr:
    fail("SSH offers more than keys: " + r.stderr)
print("    " + f["settings"])
m.off()
check_card(disk, "Windows files")
if SECRET in "".join(file_systems(disk, fat=False)[1]):
    fail("a password in the start log")
if b"in use now" not in get(disk, "result.txt"):
    fail("result.txt: %r" % get(disk, "result.txt"))

# A mistake changes nothing, and what was set before stays
wrong = b"[device]\nhostname = \"other\"\ncolour = \"red\"\n"
put(disk, "gluur.toml", wrong)
m = Machine(disk, "wrong")
m.wait()
check_imported(m, "a mistake")
f = fact(m)
m.off()
if "NOT imported" not in f["settings"] or b"line 3" not in get(disk, "result.txt") or get(disk, "gluur.toml") != wrong:
    fail("a mistake: %s %r" % (f, get(disk, "result.txt")))

# The program hangs
put(disk, "gluur.toml", b"[device]\nhostname = \"other\"\n")
m = Machine(disk, "hangs")
m.wait()
m.run("mv /usr/bin/gluur /usr/bin/gluur.good; printf '#!/bin/sh\\nsleep 1000\\n' > /usr/bin/gluur; chmod 755 /usr/bin/gluur")
m.off()
put(disk, "gluur.toml", b"[device]\nhostname = \"third\"\n")
m = Machine(disk, "hangs")
took = m.wait(server=False)
f = fact(m)
# It is the Rust server that hangs here, so nothing manages the network. SSH works all the same.
if m.run("hostname") != "other\n" or "NOT imported" not in f["settings"] or f["server"] != ("0" if RUST else "1"):
    fail("a program that hangs: %s" % f)
m.run("mv /usr/bin/gluur.good /usr/bin/gluur")
m.off()
print("    a program that hangs: the start takes %d s" % took)

# SSH off, and on again on a full partition
put(disk, "gluur.toml", b"[ssh]\nenabled = false\n")
without_ssh(disk, "ssh-off")
without_ssh(disk, "ssh-off")
put(disk, "gluur.toml", TOML)
left = int(re.search(r"([\d ]+) bytes free", subprocess.run(["mdir", "-i", fat(disk), "::"], text=True, stdout=subprocess.PIPE).stdout).group(1).replace(" ", ""))
put(disk, "large", b"x" * left)
m = Machine(disk, "full")
m.wait()
check_imported(m, "a full partition")
print("    full: " + fact(m)["settings"])
m.off()
if {"gluur.toml", "gluur.toml.old"} & on_card(disk):
    fail("a full partition: the file with the password is still there")

# Damaged in several ways. The start and /data do not depend on it.
with open(disk, "rb") as f:
    f.seek(CONFIG * 512)
    good = f.read(1 << 20)
for what, at, data in ("first sector", 0, bytes(512)), ("tables and folder", 2048, random.Random(2).randbytes(80 << 10)), ("random", 0, random.Random(3).randbytes(1 << 20)):
    with open(disk, "r+b") as f:
        f.seek(CONFIG * 512)
        f.write(good)
        f.seek(CONFIG * 512 + at)
        f.write(data)
    m = Machine(disk, "broken")
    m.wait()
    f = fact(m)
    check_data(f, "damaged: " + what, (4 * GB // 512 - SYSTEM_END) >> 11)
    if RUST:
        log_in(m, "damaged: " + what)
        if closed(m) or first_visitor(m)[0] < 300:
            fail("damaged, %s: with an administrator this changes nothing" % what)
    print("    damaged, %s: %s" % (what, f["settings"]))
    m.off()
if RUST:
    # The partition is whole again. A fixed address, the one that QEMU gives anyway; the name server is another one.
    with open(disk, "r+b") as f:
        f.seek(CONFIG * 512)
        f.write(good)
    put(disk, "gluur.toml", b'[network]\nmode = "fixed"\naddress = "10.0.2.15/24"\ngateway = "10.0.2.2"\ndns = ["9.9.9.9"]\n')
    m = Machine(disk, "fixed")
    m.wait()
    check_imported(m, "a fixed address")

    def network():
        return m.run("ip -4 -o addr show dev eth0 | awk '{print $4}'; ip route | grep -c ^default; tr '\\n' ' ' < /etc/resolv.conf; pidof udhcpc | wc -w").split()
    fixed = ["10.0.2.15/24", "1", "nameserver", "9.9.9.9", "0"]
    if network() != fixed:
        fail("a fixed address: %s" % network())
    status, text = log_in(m, "a fixed address").ask("GET", "/api/network")
    if status != 200 or '"possible":false' in text or "10.0.2.15" not in text:
        fail("the page does not know the network: %d %s" % (status, text))
    # The server is stopped: its address stays, and SSH with it. Then it takes over again.
    m.run("rc-service gluur stop > /dev/null 2>&1; ! pgrep -f '^/usr/bin/gluur' && sleep 90")
    if network() != fixed:
        fail("without the server: %s" % network())
    m.run("rc-service gluur start > /dev/null 2>&1; sleep 30")
    # Killed, it starts again
    m.run("pkill -9 -f '^/usr/bin/gluur (run|serve) '; sleep 45")
    m.wait()
    if fact(m)["server"] != "1" or network() != fixed:
        fail("the server does not come back: %s %s" % (fact(m), network()))
    put_back = m.run("ls -ld /run/gluur-net /var/lib/gluur/state/net /var/lib/gluur/state/web | awk '{print $1, $3}'")
    print("    " + put_back.replace("\n", "; "))
    m.off()
os.remove(disk)
key = built_in
Machine.ssh.__defaults__ = (built_in,) + Machine.ssh.__defaults__[1:]
ok("settings: Windows files, a mistake, a program that hangs, SSH off and on, a full and a damaged partition")

if RUST:
    # A board that the server does not know: it cannot start, and the device can be reached.
    disk = card("unknown", 4 * GB, board=b"other")
    m = Machine(disk, "unknown")
    took = m.wait(server=False)
    said = m.run("logread | grep -E 'gluur: (server|network):' | sed 's/.*gluur: //' | sort | uniq -c; test -e /etc/resolv.conf && pgrep -f ^/usr/bin/gluur | wc -l")
    if "starts again in 40 s" not in said or "Ethernet starts" not in said or not said.endswith("\n0\n"):
        fail("the server cannot start: " + said)
    # And when it can, it takes over.
    m.run("sed -i 's/^gluur_board=.*/gluur_board=/' /etc/conf.d/gluur; rc-service gluur restart > /dev/null 2>&1; sleep 30")
    m.wait()
    text = m.run("pidof udhcpc | wc -w; ls /run/gluur; test -e /etc/resolv.conf && echo resolv; dmesg | grep -ci oops || :")
    if fact(m)["server"] != "1" or not text.startswith("1\n") or "eth-active" in text or "resolv" not in text:
        fail("the server does not take over: " + text)
    m.off()
    os.remove(disk)
    ok("the server does not start: Ethernet with SSH after %d s; fixed address; stopped, killed and started again" % took)

    # --- the first administrator
    def visitor_becomes_owner(m, name):
        if not needs_setup(m):
            fail(name + ": the page does not ask for the first administrator")
        status, text = first_visitor(m, "owner", SECRET)
        if status >= 300:
            fail("%s: the first visitor: %d %s" % (name, status, text))
        only_the_owner(m, name)

    def only_the_owner(m, name):
        log_in(m, name)
        if needs_setup(m) or first_visitor(m)[0] < 400:
            fail(name + ": a second visitor becomes administrator")

    room4 = (4 * GB // 512 - SYSTEM_END) >> 11
    if b"gluur_usb_id=1209:0001" not in subprocess.run(["debugfs", "-R", "cat /etc/conf.d/gluur", "%s?offset=%d" % (image, SYSTEM * 512)],
                                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout:
        print("    note: no USB number in this image")
    disk = card("first", 4 * GB)  # without settings
    m = Machine(disk, "first")
    m.wait()
    check_data(fact(m), "without settings", room4)
    said = m.run("""ls /usr/bin/ip /usr/bin/udhcpc /usr/bin/wpa_supplicant 2> /dev/null
        grep -c ' 00000000000000000000000000000000:01BB ' /proc/net/tcp6 || :; pgrep -af '^/usr/bin/gluur run' | grep -o 'usb-id [^ ]*'; echo "$(pidof udhcpc | wc -w) udhcpc"
        """).split("\n")
    if said[0] != "0":
        fail("links or IPv6: %s" % said)
    print("    " + ", ".join(s for s in said[1:] if s))
    m.off()
    m = Machine(disk, "first-second")  # it still asks after another start
    m.wait()
    m.run("sed -i 's/^gluur_listen=.*/gluur_listen=[::]:443/' /etc/conf.d/gluur; rc-service gluur restart > /dev/null 2>&1; sleep 10")
    if m.run("grep -c ' 00000000000000000000000000000000:01BB ' /proc/net/tcp6 || :").strip() == "0" or not m.answer():
        fail("gluur_listen=[::]:443")
    visitor_becomes_owner(m, "without settings")
    m.run("rc-service gluur restart > /dev/null 2>&1; sleep 10")
    m.wait()
    only_the_owner(m, "after a restart of the server")
    m.off()
    m = Machine(disk, "first-third")
    m.wait()
    only_the_owner(m, "after another start")
    m.off()
    file_systems(disk)
    os.remove(disk)
    ok("without [admin]: the first visitor becomes administrator, the second does not, also after a start; IPv4 only, IPv6 by a setting")

    # --- a mistake on the card must not leave the device to the first visitor
    admin = b'[admin]\nname = "owner"\npassword = "%s"\n' % SECRET.encode()
    mistake = admin + b"[device]\nhostnam = 1\n"

    def start_closed(disk, name, why):
        """Starts, and a stranger tries all the time. Nobody gets in."""
        m = Machine(disk, name)
        s = Stranger(m)
        m.wait()
        if not needs_setup(m) or closed(m) != why or first_visitor(m, "owner", SECRET)[0] < 300:
            fail("%s: the setup is not closed because of %s: %s" % (name, why, Browser(m).ask("GET", "/api/state")))
        check_data(fact(m), name, room4)
        tries = s.stop(name)
        m.off()
        return tries

    def start_owned(disk, name):
        """Starts with an administrator, or gets one from the card. A stranger tries all the time."""
        m = Machine(disk, name)
        s = Stranger(m)
        m.wait()
        only_the_owner(m, name)
        tries = s.stop(name)
        m.off()
        return tries

    def start_open(disk, name):
        """Starts, and the first visitor can become administrator."""
        m = Machine(disk, name)
        m.wait()
        if closed(m):
            fail("%s: the setup is closed: %s" % (name, closed(m)))
        visitor_becomes_owner(m, name)
        m.off()

    def result(disk, *words, no=()):
        text = get(disk, "result.txt").decode(errors="replace")
        if [w for w in words if w not in text] or [w for w in no if w in text] or SECRET in text:
            fail("result.txt: %r" % text)

    disk = card("mistake", 4 * GB)
    put(disk, "gluur.toml", mistake)
    tries = start_closed(disk, "mistake", "mistake")
    result(disk, "line 5", "nobody can set up", no=["Open https"])
    tries += start_closed(disk, "mistake-again", "mistake")
    result(disk, "line 5", "nobody can set up", no=["Open https"])
    if get(disk, "gluur.toml") != mistake:
        fail("the file with the mistake was changed")
    after_mistake = os.path.join(work, "after")
    subprocess.run(["cp", "--sparse=always", disk, after_mistake], check=True)
    # The partition cannot be mounted any more: still closed. This is no removed file.
    with open(disk, "r+b") as f:
        f.seek(CONFIG * 512)
        sector = f.read(512)
        f.seek(CONFIG * 512)
        f.write(bytes(512))
    tries += start_closed(disk, "mistake-unreadable", "unreadable")
    # The partition is not there at all: nobody knows more than before.
    with open(disk, "r+b") as f:
        f.seek(CONFIG * 512)
        f.write(sector)
        f.seek(446 + 32)
        entry3 = f.read(16)
        f.seek(446 + 32)
        f.write(bytes(16))
    tries += start_closed(disk, "mistake-missing", "unreadable")
    with open(disk, "r+b") as f:
        f.seek(446 + 32)
        f.write(entry3)
    put(disk, "gluur.toml", admin)  # corrected
    tries += start_owned(disk, "mistake-corrected")
    result(disk, "in use now", "Open https://gluur.local/")
    if "gluur.toml" in on_card(disk):
        fail("[admin]: on the card: %s" % on_card(disk))
    # With an administrator a mistake changes nothing
    put(disk, "gluur.toml", mistake)
    tries += start_owned(disk, "mistake-later")
    file_systems(disk)
    os.remove(disk)
    subprocess.run(["cp", "--sparse=always", after_mistake, disk], check=True)
    subprocess.run(["mdel", "-i", fat(disk), "::gluur.toml"], check=True)
    start_open(disk, "mistake-removed")
    result(disk, "Open https://gluur.local/", no=["wrong", "nobody can set up"])
    os.remove(disk)
    ok("a mistake in gluur.toml: closed also after a start and with a damaged or missing partition; a correct file makes the administrator; without the file the first visitor can. A stranger was refused %d times" % tries)

    # A fresh card with a partition that cannot be mounted, and one that is good again
    disk = card("unreadable", 4 * GB)
    with open(disk, "r+b") as f:
        f.seek(CONFIG * 512)
        sector = f.read(512)
        f.seek(CONFIG * 512)
        f.write(bytes(512))
    start_closed(disk, "unreadable", "unreadable")
    with open(disk, "r+b") as f:
        f.seek(CONFIG * 512)
        f.write(sector)
    start_open(disk, "unreadable-good")
    os.remove(disk)
    # The program crashes and cannot say what is in the file
    disk = card("crash", 4 * GB)
    put(disk, "gluur.toml", admin)
    edit(disk, "/usr/bin/crash", lambda old: b"""#!/bin/sh
case "$*" in "import-config --from "*) kill -9 $$ ;; esac
exec /usr/bin/gluur "$@"
""", "0100755")
    # gluur-config reads its own copy of the settings; "server-run" goes on with the program itself.
    edit(disk, "/usr/lib/gluur/config", lambda text: text.replace(b"\nOUT=$gluur_state/system\n", b"\nOUT=$gluur_state/system\ngluur_program=/usr/bin/crash\n"), "0100755")
    start_closed(disk, "crash", "unreadable")
    os.remove(disk)
    # A wrong name, as Windows makes it. It closes the setup until it is right, or gone.
    disk, copy = card("name", 4 * GB), os.path.join(work, "copy")
    put(disk, "gluur.toml.txt", windows(admin))
    start_closed(disk, "name", "name")
    result(disk, "gluur.toml.txt", no=["Open https"])
    start_closed(disk, "name-again", "name")
    subprocess.run(["cp", "--sparse=always", disk, copy], check=True)
    subprocess.run(["mren", "-i", fat(disk), "::gluur.toml.txt", "::gluur.toml"], check=True)
    start_owned(disk, "name-right")
    result(disk, "in use now", "Open https://gluur.local/")
    os.remove(disk)
    subprocess.run(["mdel", "-i", fat(copy), "::gluur.toml.txt"], check=True)
    # The example with another end, and nothing filled in, is no mistake.
    put(copy, "gluur.toml.example.txt", get(copy, "gluur.toml.example"))
    start_open(copy, "name-gone")
    result(copy, "Open https://gluur.local/", no=["wrong", "gluur.toml.txt"])
    os.remove(copy)
    ok("closed: a partition that cannot be mounted, until it is good; a program that crashes; gluur.toml.txt, until it has the right name or is gone")

    # Power cuts around the import. After each one the card starts again, while a stranger tries all the time.
    log = os.path.join(work, "writes")
    rolling = os.path.join(work, "rolling")

    def cut_import(what, before, start, check, few):
        """before: the card. start: with it, logged. check: a start of a card that got only the first writes."""
        open(log, "wb").close()
        subprocess.run(["cp", "--sparse=always", before, rolling], check=True)
        m = Machine(before, what + "-logged", log)
        s = Stranger(m)
        m.wait()
        start(m)
        s.stop(what + ", logged")
        m.off()
        os.remove(before)
        # From the first write to the card, or to the state of the server, until the last one to the card and what follows at
        # once. Much later the same blocks are written again for other reasons.
        flow = [(sector, data) for sector, data in writes() if data]
        marks = [i for i, (sector, data) in enumerate(flow, 1) if CONFIG <= sector < SYSTEM or
                 re.search(rb"setup-closed|auth\.toml|auth\.import|\[\[user", data)]
        last = max(i for i, (sector, _) in enumerate(flow, 1) if CONFIG <= sector < SYSTEM) + 150
        marks = [i for i in marks if i <= last]
        first, last = max(0, marks[0] - 3), min(len(flow), last)
        dice = random.Random(5)
        cuts = set(dice.sample(range(first, last + 1), min(few, last + 1 - first))) | {first, last}
        near = [i + d for i in marks for d in (-1, 0)]
        cuts |= set(dice.sample(near, min(few, len(near))))
        del flow
        print("    %s: the import is in the writes %d to %d; %d of them to the card or with a user; %d cuts" % (what, first, last, len(marks), len(cuts)), flush=True)
        stream, done, seen, one = (w for w in writes() if w[1]), 0, {}, os.path.join(work, "cut")
        with open(rolling, "r+b", buffering=0) as target:
            for cut in sorted(cuts):
                while done < cut:
                    sector, data = next(stream)
                    target.seek(sector * 512)
                    target.write(data)
                    done += 1
                subprocess.run(["cp", "--sparse=always", rolling, one], check=True)
                left = ", ".join(sorted(on_card(one) & {"gluur.toml", "gluur.toml.old"})) or "no file"
                seen[left] = seen.get(left, 0) + 1
                check(one, "%s-cut%d" % (what, cut))
                file_systems(one, fat=False)
                os.remove(one)
        os.remove(rolling)
        os.remove(log)
        print("    %s: on the card after the cut: %s" % (what, seen), flush=True)
        return len(cuts)

    few = int(os.environ.get("IMPORT_CUTS", "8"))
    # The first start with a mistake: closed, before and after the note about it is written.
    disk = card("cuts", 4 * GB)
    put(disk, "gluur.toml", mistake)
    total = cut_import("mistake", disk, lambda m: None, lambda d, n: start_closed(d, n, "mistake"), few)
    # The first start with a correct file.
    disk = card("cuts", 4 * GB)
    put(disk, "gluur.toml", admin)
    total += cut_import("admin", disk, lambda m: only_the_owner(m, "admin, logged"), start_owned, few)
    # The correct file after a mistake: the note goes away, but only when there is an administrator.
    put(after_mistake, "gluur.toml", admin)
    total += cut_import("corrected", after_mistake, lambda m: only_the_owner(m, "corrected, logged"), start_owned, few)
    ok("power cut at %d places around the import, with a mistake, without, and corrected: no stranger became administrator" % total)

    # Power cuts while the first visitor becomes administrator
    log = os.path.join(work, "writes")
    open(log, "wb").close()
    disk = card("first", 4 * GB)
    rolling = os.path.join(work, "rolling")
    subprocess.run(["cp", "--sparse=always", disk, rolling], check=True)
    m = Machine(disk, "first-logged", log)
    m.wait()

    def written():
        m.run("sync")
        time.sleep(3)
        return sum(1 for _, d in writes() if d)

    begin = written()
    if not needs_setup(m) or first_visitor(m, "owner", SECRET)[0] >= 300:
        fail("the first visitor, logged")
    answered = sum(1 for _, d in writes() if d)
    only_the_owner(m, "logged")
    end = written()
    m.off()
    os.remove(disk)
    disk = os.path.join(work, "cut")
    # Most of them from just before the administrator is written until the visitor has the answer
    stored = next((i for i, d in enumerate((d for _, d in writes() if d), 1) if i > begin and b'"owner"' in d), 0)
    if not begin < stored <= answered <= end:
        fail("the order of the writes: %s" % ((begin, stored, answered, end),))
    places, pick = range(stored - 2, answered + 1), int(os.environ.get("FIRST_CUTS", "20"))
    cuts = {begin, answered, end} | set(random.Random(4).sample(places, min(len(places), pick)))
    print("    %d sectors written, the administrator from %d to %d; %d cuts" % (end - begin, stored - begin, answered - begin, len(cuts)), flush=True)
    stream, done, users = (w for w in writes() if w[1]), 0, 0
    with open(rolling, "r+b", buffering=0) as target:
        for cut in sorted(cuts):
            while done < cut:
                sector, data = next(stream)
                target.seek(sector * 512)
                target.write(data)
                done += 1
            subprocess.run(["cp", "--sparse=always", rolling, disk], check=True)
            name = "first visitor: cut after %d" % cut
            m = Machine(disk, "first-cut%d" % cut)
            m.wait()
            check_data(fact(m), name, room4)
            if needs_setup(m):
                if cut >= answered or users:
                    fail(name + ": the administrator is gone")
                visitor_becomes_owner(m, name)
            else:
                if cut == begin:
                    fail(name + ": there is an administrator already")
                users += 1
                only_the_owner(m, name)
            m.off()
            file_systems(disk, fat=False)
            os.remove(disk)
    os.remove(rolling)
    ok("power cut at %d places while the first visitor becomes administrator: %d times before, %d times after it was stored" % (len(cuts), len(cuts) - users, users))

# --- power cuts, with settings to import at the same first start
log = os.path.join(work, "writes")
open(log, "wb").close()
size = 4 * GB
disk = card("logged", size)
add_program(disk)
put(disk, "gluur.toml", TOML)
put(disk, "authorized_keys", KEYS)
put(disk, "tls.crt", CERT)
put(disk, "tls.key", TLS)
rolling = os.path.join(work, "rolling")
subprocess.run(["cp", "--sparse=always", disk, rolling], check=True)
m = Machine(disk, "logged", log)
m.wait()
m.run("echo 'of the owner' > /data/file && sync")
time.sleep(2)


file_there = sum(1 for s, d in writes() if d)
m.run("sync")
m.off()
all_writes = [(s, len(d)) for s, d in writes() if d]
if any(n > 512 for _, n in all_writes):
    print("    note: some writes are larger than a sector")


def region(sector):
    return "table" if sector == 0 else "boot" if sector < CONFIG else "config" if sector < SYSTEM else "system" if sector < SYSTEM_END else "data"


where = [region(s) for s, _ in all_writes]
entry = where.index("table")
cuts = {entry, entry + 1}
# Before and after each time that the writing moves to or from partition 4 ...
moves = [i for i in range(1, len(where)) if where[i] != where[i - 1] and "data" in (where[i], where[i - 1])]
cuts |= {i for i in moves if i < file_there}
# ... the same for the configuration partition ...
imports = [i for i in range(1, len(where)) if where[i] != where[i - 1] and "config" in (where[i], where[i - 1])]
first, last = where.index("data"), max(i for i in moves if i < file_there)
# ... and spread over the growing, the formatting, and what comes after the file is there.
dice = random.Random(1)
few = int(os.environ.get("CUTS", "10"))
begin = where.index("system")
cuts |= {dice.randrange(begin, entry) for _ in range(few)}
cuts |= {dice.randrange(first, last) for _ in range(few)}
late = {file_there + dice.randrange(0, max(1, len(where) - file_there)) for _ in range(few // 2)} | {file_there, len(where)}
# ... also when the owner's files are gone, and the system has not applied anything yet.
applied = {imports[-1] + i for i in (0, 1, 8)}
cuts |= applied
cuts |= set(dice.sample(imports, min(len(imports), few * 2)))
cuts = sorted(cuts)
limit = int(os.environ.get("MOVES", "40"))
if len(cuts) > limit:
    must = {entry, entry + 1} | applied
    cuts = sorted(must | set(dice.sample([c for c in cuts if c not in must], limit - len(must))))
print("    %d sectors written, settings from %d to %d, table at %d, partition 4 from %d; %d cuts before and %d after the owner's file" %
      (len(where), imports[0], imports[-1], entry, first, len(cuts), len(late)), flush=True)

os.remove(disk)
stream, done = (w for w in writes() if w[1]), 0
results = {}
with open(rolling, "r+b", buffering=0) as target:
    for cut in sorted(set(cuts) | late):
        while done < cut:
            sector, data = next(stream)
            target.seek(sector * 512)
            target.write(data)
            done += 1
        one = os.path.join(work, "cut")
        subprocess.run(["cp", "--sparse=always", rolling, one], check=True)
        m = Machine(one, "cut%d" % cut)
        m.wait()
        f = fact(m)
        check_data(f, "cut after %d" % cut, (size // 512 - SYSTEM_END) >> 11)
        check_imported(m, "cut after %d" % cut)
        if cut in late:
            if m.ssh("cat /data/file").stdout != "of the owner\n" or "formatting" in f["said"]:
                fail("cut after %d: the owner's file is gone: %s" % (cut, f))
        m.off()
        file_systems(one, fat=False)
        check_card(one, "cut after %d" % cut)
        said = re.sub(r"\d+", "N", f["settings"] + " | " + f["said"])
        results[said] = results.get(said, 0) + 1
        os.remove(one)
os.remove(rolling)
os.remove(log)
for said, times in sorted(results.items(), key=lambda x: -x[1]):
    print("    %d times: %s" % (times, said))
ok("power cut after %d different sectors of the first start: the next start repairs it, all settings are there, and the owner's file stays" % len(set(cuts) | late))

# --- killed again and again on one card
disk = card("again", 8 * GB)
seconds = []
for n in range(int(os.environ.get("KILLS", "12"))):
    m = Machine(disk, "again")
    seconds.append(round(dice.uniform(3, 20), 1))
    time.sleep(seconds[-1])
    m.process.kill()
    m.process.wait()
m = Machine(disk, "again")
m.wait()
check_data(fact(m), "again", (8 * GB // 512 - SYSTEM_END) >> 11)
m.off()
file_systems(disk, fat=False)
os.remove(disk)
ok("killed %d times in a row, after %s s" % (len(seconds), " ".join(map(str, seconds))))

for what, times in spent.items():
    print("    %s: %d times, %d to %d s, together %d s" % (what, len(times), min(times), max(times), sum(times)))
print("    all: %d s" % (time.time() - BEGIN))
