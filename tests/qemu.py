#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Starts an image in QEMU, from an emulated SD card, and looks at the result.

    tests/qemu.py IMAGE KEY KERNEL WORK

The second half cuts the power: QEMU writes down every sector that goes to the
card during a first start, and cards are made that got only the first N of them.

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
import random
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
GB = 1 << 30
SYSTEM_END = 65536 + 4194304
MODULES = ("sdhci-pci", "mmc_block", "ext4", "vfat", "nls_cp437", "nls_ascii", "nls_utf8", "exfat", "configfs",
           "virtio_pci", "virtio_net", "af_packet", "libcomposite", "tun", "nf_tables", "nft_compat", "xt_state",
           "xt_tcpudp", "nf_conntrack", "crc32c")
ROOM = 3 << 30  # what the disk copies can take
image, key, kernel, work = map(os.path.abspath, sys.argv[1:5])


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
    init = fit.cpio(gzip.decompress(original))["init"]
    with open(os.path.join(kernel, "bin/busybox.static"), "rb") as f:
        files.append(("busybox", 0o100755, f.read()))
    files += [("init", 0o100755, script.encode()), ("init.board", 0o100755, init)]
    path = os.path.join(work, "ramdisk")
    with open(path, "wb") as f:
        f.write(original.ljust(len(original) + 3 & ~3, b"\0") + gzip.compress(archive(files), 1))
    return path


class Machine:
    def __init__(self, disk, name, log=None):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.web = s.getsockname()[1]
        self.name = name
        self.console = os.path.join(work, name + ".console")
        self.known = os.path.join(work, name + ".known")
        self.started = time.time()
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
        begin, silent = time.time(), 0
        end = begin + limit
        while time.time() < end:
            if shutil.disk_usage(work).free < 1 << 30:
                self.process.kill()
                fail("the disk copies take too much room")
            if self.process.poll() is not None:
                fail("QEMU ended: " + self.tail())
            try:
                r = self.ssh("test -e /run/gluur/started && ! pidof resize2fs parted > /dev/null && echo up", timeout=30)
                if r.stdout.strip() == "up":
                    spent["start"].append(time.time() - begin)
                    took = round(time.time() - self.started)
                    if took > 60:
                        print("    slow: %s took %d s; %d questions over SSH got no answer in time; the system says %s" % (
                            self.name, took, silent, self.run("cat /proc/uptime; grep -h 'end of the start' /boot/log/* | tail -1").replace("\n", ", ")),
                              flush=True)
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


def card(name, size):
    """A new card with the image on it. QEMU wants a power of two."""
    path = os.path.join(work, name)
    subprocess.run(["cp", "--sparse=always", image, path], check=True)
    os.truncate(path, size)
    return path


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
    for number, (start, count) in enumerate(parts[:3], 1):
        if not count:
            continue
        path = os.path.join(work, "part")
        subprocess.run(["dd", "if=" + disk, "of=" + path, "bs=1M", "iflag=skip_bytes,count_bytes", "conv=sparse",
                        "status=none", "skip=%d" % (start * 512), "count=%d" % (count * 512)], check=True)
        if number == 1 and not fat:
            logs = texts = r = None
        elif number == 1:
            r = subprocess.run(["fsck.fat", "-n", path], text=True, stdout=subprocess.PIPE)
            logs = subprocess.run(["mdir", "-b", "-i", path, "::log"], text=True, stdout=subprocess.PIPE).stdout.split()
            texts = [subprocess.run(["mtype", "-i", path, name], text=True, stdout=subprocess.PIPE).stdout for name in logs]
        else:
            os.truncate(path, count * 512)
            r = subprocess.run(["e2fsck", "-fn", path], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r and r.returncode:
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
        echo "note $(ls /var/lib/gluur 2> /dev/null)"
        echo "name $(ls /dev/mmcblk0p3 2> /dev/null)"
        echo "server $(pidof NanoKVM-Server | wc -w)"
        echo "said $(logread | sed -n 's,.* /data: ,,p' | tr '\\n' ';')"
    """)
    return dict(line.split(" ", 1) for line in text.splitlines())


def check_data(f, name, room):
    """/data is there as it should be."""
    if not f["data"].startswith("/dev/mmcblk0p3 ext4 rw,") or not {"nosuid", "nodev", "noexec"} <= set(f["data"].split()[2].split(",")):
        fail("%s: /data: %s" % (name, f))
    if f["note"] or f["name"] or f["server"] != "1":
        fail("%s: %s" % (name, f))
    if not 1900 < int(f["size"]) < 2048 or not room * 0.95 - 64 < int(f["room"]) < room:
        fail("%s: sizes: %s" % (name, f))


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
    if table(disk)[1:] != [(65536, 4194304), (SYSTEM_END, count), (0, 0)]:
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
                state["helper"] != "0" or state["kvm"] != "1":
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
            /etc/init.d/gluur-data restart > /dev/null 2>&1; cat /data/file > /dev/null || exit 4
            [ ! -e /dev/mmcblk0p3 ] || exit 5
        """)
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
        for part in ("######## end of the start", "== services", "inet 10.0.2.15", "Starting Ethernet",
                     "Loading the video modules", "Setting up the board", "/data: "):
            if part not in text:
                fail("the start log lacks %r" % part)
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
if f["data"] or "too small" not in f["said"] or f["server"] != "1" or table(two)[2] != (0, 0) or int(f["size"]) < 1800:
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
if table(used)[2] != (0, 0):
    fail("the image has a partition 3")
m = Machine(used, "used")
m.wait()
f = fact(m)
check_data(f, "used card", (4 * GB // 512 - SYSTEM_END) >> 11)
if m.run("cat /data/file") != "of the owner\n" or "kept" not in f["said"]:
    fail("a new image loses /data: %s" % f)
print("    new image on a used card: " + f["said"])
m.off()
file_systems(used)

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
        fail("%s: partition 3 was written to" % what)
print("    damaged: " + f["said"])
m = Machine(used, "erase")
m.wait()
m.run("/usr/lib/gluur/data erase")
check_data(fact(m), "erase", (4 * GB // 512 - SYSTEM_END) >> 11)
m.off()
os.remove(used)
os.remove(keep)
ok("the system runs without /data: card too small, partition damaged or not ours; and a new image keeps the old data")

# --- power cuts
log = os.path.join(work, "writes")
open(log, "wb").close()
size = 4 * GB
disk = card("logged", size)
m = Machine(disk, "logged", log)
m.wait()
m.run("echo 'of the owner' > /data/file && sync")
time.sleep(2)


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


file_there = sum(1 for s, d in writes() if d)
m.run("sync")
m.off()
all_writes = [(s, len(d)) for s, d in writes() if d]
if any(n > 512 for _, n in all_writes):
    print("    note: some writes are larger than a sector")


def region(sector):
    return "table" if sector == 0 else "boot" if sector < 65536 else "system" if sector < SYSTEM_END else "data"


where = [region(s) for s, _ in all_writes]
entry = where.index("table")
cuts = {entry, entry + 1}
# Before and after each time that the writing moves to or from partition 3 ...
moves = [i for i in range(1, len(where)) if where[i] != where[i - 1] and "data" in (where[i], where[i - 1])]
cuts |= {i for i in moves if i < file_there}
first, last = where.index("data"), max(i for i in moves if i < file_there)
# ... and spread over the growing, the formatting, and what comes after the file is there.
dice = random.Random(1)
few = int(os.environ.get("CUTS", "10"))
begin = where.index("system")
cuts |= {dice.randrange(begin, entry) for _ in range(few)}
cuts |= {dice.randrange(first, last) for _ in range(few)}
late = {file_there + dice.randrange(0, max(1, len(where) - file_there)) for _ in range(few // 2)} | {file_there, len(where)}
cuts = sorted(cuts)
limit = int(os.environ.get("MOVES", "40"))
if len(cuts) > limit:
    must = {entry, entry + 1}
    cuts = sorted(must | set(dice.sample([c for c in cuts if c not in must], limit - 2)))
print("    %d sectors written, table at %d, partition 3 from %d; %d cuts before and %d after the owner's file" %
      (len(where), entry, first, len(cuts), len(late)), flush=True)

os.remove(disk)
rolling = card("rolling", size)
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
        if cut in late:
            if m.ssh("cat /data/file").stdout != "of the owner\n" or "formatting" in f["said"]:
                fail("cut after %d: the owner's file is gone: %s" % (cut, f))
        m.off()
        file_systems(one, fat=False)
        said = re.sub(r"\d+", "N", f["said"])
        results[said] = results.get(said, 0) + 1
        os.remove(one)
os.remove(rolling)
os.remove(log)
for said, times in sorted(results.items(), key=lambda x: -x[1]):
    print("    %d times: %s" % (times, said))
ok("power cut after %d different sectors of the first start: the next start repairs it, and the owner's file stays" % len(set(cuts) | late))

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
