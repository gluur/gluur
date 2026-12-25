#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Starts an image in QEMU, from an emulated SD card, and looks at the result.

    tests/qemu.py IMAGE KEY KERNEL WORK

IMAGE was built with KEY.pub as authorized_keys and no flags. KERNEL holds the
unpacked packages linux-lts and busybox-static of Alpine for riscv64. The kernel
of the board does not run in QEMU, and the busybox in its ramdisk uses vector
instructions of the chip that QEMU does not know. So the ramdisk is the one in
the image's boot.sd with its own init script, but with Alpine's busybox, and the
drivers of the other kernel are loaded first. WORK is a directory for the disk
copies.

Needs qemu-system-riscv64, ssh, mtools, fsck.fat and e2fsprogs.
"""
import gzip
import hashlib
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import fit  # noqa: E402

os.environ["PATH"] += ":/usr/sbin:/sbin"
MB = 1 << 20
CARD = 16 << 30  # QEMU wants a power of two
MODULES = ("sdhci-pci", "mmc_block", "ext4", "vfat", "nls_cp437", "nls_ascii", "nls_utf8", "exfat", "configfs",
           "virtio_pci", "virtio_net", "af_packet", "libcomposite", "tun", "nf_tables", "nft_compat", "xt_state",
           "xt_tcpudp", "nf_conntrack", "crc32c")
ROOM = 3 << 30  # what the disk copies can take
image, key, kernel, work = map(os.path.abspath, sys.argv[1:5])


def fail(text):
    sys.exit("FAIL: " + text)


def ok(text):
    print("ok: " + text, flush=True)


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
    init = fit.cpio(gzip.decompress(original))["init"]
    with open(os.path.join(kernel, "bin/busybox.static"), "rb") as f:
        files.append(("busybox", 0o100755, f.read()))
    files += [("init", 0o100755, script.encode()), ("init.board", 0o100755, init)]
    path = os.path.join(work, "ramdisk")
    with open(path, "wb") as f:
        f.write(original.ljust(len(original) + 3 & ~3, b"\0") + gzip.compress(archive(files), 1))
    return path


class Machine:
    def __init__(self, disk, name):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.web = s.getsockname()[1]
        self.console = os.path.join(work, name + ".console")
        self.known = os.path.join(work, name + ".known")
        self.started = time.time()
        qemu = os.environ.get("QEMU", "qemu-system-riscv64").split()
        self.process = subprocess.Popen(
            qemu + ["-M", "virt", "-cpu", "thead-c906", "-m", "512", "-smp", "1", "-display", "none", "-monitor", "none",
                    "-serial", "file:" + self.console, "-kernel", linux,
                    "-initrd", rd, "-append", "root=/dev/mmcblk0p2 rootwait rw console=ttyS0,115200 earlycon=sbi loglevel=6",
                    "-device", "sdhci-pci", "-device", "sd-card,drive=card",
                    "-drive", "id=card,if=none,format=raw,file=" + disk,
                    "-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:%d-:22,hostfwd=tcp:127.0.0.1:%d-:80" % (self.port, self.web),
                    "-device", "virtio-net-pci,netdev=n,romfile="], stdin=subprocess.DEVNULL)

    def ssh(self, command, identity=key, timeout=120):
        return subprocess.run(["ssh", "-F", "none", "-i", identity, "-p", str(self.port), "-o", "IdentitiesOnly=yes",
                               "-o", "IdentityAgent=none", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + self.known,
                               "root@127.0.0.1", command], text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def tail(self):
        return open(self.console, errors="replace").read()[-4000:]

    def wait(self, limit=600):
        """Until the start is finished, which the start log knows."""
        end = time.time() + limit
        while time.time() < end:
            if shutil.disk_usage(work).free < 1 << 30:
                self.process.kill()
                fail("the disk copies take too much room")
            if self.process.poll() is not None:
                fail("QEMU ended: " + self.tail())
            try:
                r = self.ssh("test -e /run/gluur/started && ! pidof resize2fs parted > /dev/null && echo up", timeout=30)
                if r.stdout.strip() == "up":
                    return round(time.time() - self.started)
            except subprocess.TimeoutExpired:
                pass
            time.sleep(3)
        fail("does not come up: " + self.tail())

    def run(self, command):
        r = self.ssh(command)
        if r.returncode:
            fail("%s: %s%s" % (command, r.stdout, r.stderr))
        return r.stdout

    def off(self):
        self.ssh("sync; poweroff")
        try:
            self.process.wait(120)
        except subprocess.TimeoutExpired:
            self.process.kill()
            fail("does not switch off: " + self.tail())


def card(name, keep=None):
    """A card with the image on it. keep: a used card whose partition 3 stays."""
    path = os.path.join(work, name)
    if keep:
        with open(keep, "r+b") as old, open(image, "rb") as new:
            old.seek(478)
            entry = old.read(16)
            old.seek(0)
            shutil.copyfileobj(new, old, MB)
            old.seek(478)
            old.write(entry)
        return keep
    subprocess.run(["cp", "--sparse=always", image, path], check=True)
    os.truncate(path, CARD)
    return path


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


def file_systems(disk):
    parts = table(disk)
    for number, (start, count) in enumerate(parts[:2], 1):
        path = os.path.join(work, "part")
        subprocess.run(["dd", "if=" + disk, "of=" + path, "bs=1M", "iflag=skip_bytes,count_bytes", "conv=sparse",
                        "status=none", "skip=%d" % (start * 512), "count=%d" % (count * 512)], check=True)
        if number == 1:
            r = subprocess.run(["fsck.fat", "-n", path], text=True, stdout=subprocess.PIPE)
            logs = subprocess.run(["mdir", "-b", "-i", path, "::log"], text=True, stdout=subprocess.PIPE).stdout.split()
            texts = [subprocess.run(["mtype", "-i", path, name], text=True, stdout=subprocess.PIPE).stdout for name in logs]
        else:
            r = subprocess.run(["e2fsck", "-fn", path], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode:
            fail("partition %d is damaged: %s" % (number, r.stdout))
        os.remove(path)
    return logs, texts


room()
rd = ramdisk()
linux = os.path.join(work, "linux")  # QEMU does not unpack it
with gzip.open(os.path.join(kernel, "boot/vmlinuz-lts")) as f, open(linux, "wb") as out:
    shutil.copyfileobj(f, out)

# --- the first and the second start
disk = card("one")
m = Machine(disk, "one")
seconds = m.wait()
root = m.run("""
    echo "root $(mountpoint -d /) $(cat /sys/class/block/mmcblk0p2/dev)"
    echo "size $(df -k / | awk 'NR == 2 {print $2}')"
    echo "third $(ls /dev/mmcblk0p3 2> /dev/null)"
    echo "shadow $(grep ^root /etc/shadow)"
    echo "weblogin $(ls /etc/kvm/pwd 2> /dev/null)"
    echo "image $(cat /etc/gluur-image)"
    echo "kvm $(pidof kvm_system | wc -w) server $(pidof NanoKVM-Server | wc -w)"
    echo "helper $(/kvmapp/kvm_system/kvm_system --migrate > /dev/null 2>&1; echo $?)"
""")
state = dict(line.split(" ", 1) for line in root.splitlines())
print("    " + root.strip().replace("\n", "\n    "))
if len(set(state["root"].split())) != 1:
    fail("the root file system is not partition 2")
if not 7.5e6 < int(state["size"]) < 8.4e6:
    fail("the root file system did not grow")
if state["third"] or table(disk)[2] != (0, 0):
    fail("a third partition without usb.disk0")
if not state["shadow"].startswith("root:*:") or state["weblogin"]:
    fail("a password is set")
if state["helper"] != "0":
    fail("kvm_system does not run")
ok("starts up to SSH with the board's ramdisk in %d s (emulated); root is partition 2 and grew to 8 GB" % seconds)

other = os.path.join(work, "other")
if not os.path.exists(other):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True)
r = m.ssh("true", identity=other)
if r.returncode == 0 or "Permission denied" not in r.stderr:
    fail("another key can log in: " + r.stderr)
print("    sign-in methods offered: " + re.search(r"\((.*)\)", r.stderr).group(1))
first_keys = m.run("cat /etc/ssh/ssh_host_*.pub")
status = m.run("rc-status -a; rc-status --crashed || :")
stopped = re.findall(r"^ (\S+) +\[ +(?:stopped|crashed) ", status, re.M)
if set(stopped) - {"savecache", "killprocs", "mount-ro"}:
    fail("services: " + status)
ok("another key is refused, all services run")

m.ssh("reboot")
time.sleep(20)
seconds = m.wait()
if m.run("cat /etc/ssh/ssh_host_*.pub") != first_keys:
    fail("the host keys changed")
if m.run("ls /boot/log").split() != ["start-0001.txt", "start-0002.txt"]:
    fail("start logs: " + m.run("ls /boot/log"))
m.off()
logs, texts = file_systems(disk)
for text in texts:
    for part in ("######## end of the start", "== services", "inet 10.0.2.15", "Starting Ethernet",
                 "Loading the video modules", "Setting up the board"):
        if part not in text:
            fail("the start log lacks %r" % part)
if "growing the system partition" not in texts[0] or "growing" in texts[1]:
    fail("the partition has to grow at the first start only")
if re.search(r"PRIVATE|ssh-ed25519 AAAA", "".join(texts)):
    fail("a key in the start log")
with open(os.path.join(work, "start-log.txt"), "w") as f:
    f.write(texts[0])
ok("second start after a restart: same host keys, two start logs on partition 1, file systems clean")

# --- another card from the same image
os.remove(disk)
disk = card("two")
with open(disk, "r+b") as f:
    pass
p1 = "%s@@512" % disk
subprocess.run(["mcopy", "-i", p1, "-", "::usb.disk0"], input=b"", check=True)
m = Machine(disk, "two")
m.wait()
if m.run("cat /etc/ssh/ssh_host_*.pub") == first_keys:
    fail("two cards have the same host keys")
found = m.run("awk '$2 == \"/data\" {print $1, $3, substr($4, 1, 2)}' /proc/mounts")
if found.strip() != "/dev/mmcblk0p3 exfat ro":
    fail("/data: " + found)
m.run("mount -o remount,rw /data && echo 'of the owner' > /data/file && sync && mount -o remount,ro /data")
m.off()
ok("a second card gets other host keys; with usb.disk0 partition 3 is made once and mounted read-only")

# --- the image over a system that has data
start, count = table(disk)[2]
before = digest(disk, start * 512, count * 512)
card("two", keep=disk)
subprocess.run(["mcopy", "-i", p1, "-", "::usb.disk0"], input=b"", check=True)
m = Machine(disk, "three")
m.wait()
if m.run("cat /data/file").strip() != "of the owner":
    fail("the data is gone")
size = int(m.run("df -k / | awk 'NR == 2 {print $2}'"))
m.off()
if table(disk)[2] != (start, count) or digest(disk, start * 512, count * 512) != before:
    fail("partition 3 changed")
file_systems(disk)
ok("with an existing partition 3 nothing in it changes, and the system stays at %d MB" % (size >> 10))
