#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Does card/uEnv.txt start the right system? Runs its commands in U-Boot in QEMU, with every state of the mark and with faults.

    images/nanokvm/tests/uboot.py UBOOT KERNEL BOOT.SD WORK
    images/nanokvm/tests/uboot.py commands FIP.BIN      # prints the start commands in a boot loader, for uboot.sh

UBOOT is u-boot.bin from uboot.sh. KERNEL is a kernel (Image) that runs in QEMU. BOOT.SD is that of a release: it gives the form of the
image that U-Boot loads. QEMU=COMMAND and JOBS=NUMBER are possible.

This proves the commands. It proves nothing about the program on the card, which is another build with the driver of the board's SD card.
"""
import concurrent.futures
import itertools
import lzma
import os
import re
import struct
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import disk  # noqa: E402
import fat16  # noqa: E402
import fit  # noqa: E402
import mark  # noqa: E402
from define import Fat  # noqa: E402

QEMU = os.environ.get("QEMU", "qemu-system-riscv64").split() + "-M virt -cpu thead-c906 -m 512 -smp 1 -display none -monitor none -no-reboot -device i6300esb".split()
KERNEL = {"a": 0x99000, "b": 0xa1000}
ROOT = {"a": 2, "b": 7}
BAD = bytes(range(256)) * 2
LEVEL = 6  # of the messages of Linux on the serial port
CONSOLE = "ttyS1,115200"
LOUD = b"othbootargs=earlycon=sbi riscv.fwsz=0x80000 release loglevel=8\n"
FILE = "uEnv.txt"
IN_KERNEL = 5 << 20  # a byte of Linux itself, in its file
DRIVE = ("-device", "sdhci-pci", "-device", "sd-card,drive=card", "-drive", "id=card,if=none,format=raw,file.driver=")
with open(os.path.join(HERE, "..", "card", FILE), "rb") as f:
    SCRIPT = f.read()


def expected(first, second, good):
    """What has to start, and the mark that has to be on the card then: written again here, without looking at uEnv.txt"""
    copies = [mark.unpack(first), mark.unpack(second)]
    valid = [c for c in copies if c]
    if not valid:
        n, keep, once = 0, "a", False
    else:
        n, keep, once = max(valid, key=lambda c: c[0])
    newer = 1 if copies[1] and (not copies[0] or copies[1][0] > copies[0][0]) else 0
    other = "b" if keep == "a" else "a"
    order = [(keep, "kept"), (other, "other")]
    blocks = [first, second]
    if valid and once:
        order.insert(0, (other, "trial"))
        blocks[1 - newer] = mark.pack(n + 1, keep, False)
    return next((o for o in order if o[0] in good), None), blocks


class Card:
    def __init__(self, work, kernels, more=b""):
        self.work, self.kernels = work, kernels
        p1 = Fat("boot", number=1, start=512, size=65535 * 512, label="boot", kind=0x0c, active=True)
        self.head = disk.table([p1], bytes(20)) + fat16.make(65535, "boot", [(FILE, SCRIPT + more + b"\0")])[0]

    def make(self, name, first, second, good):
        path = os.path.join(self.work, name)
        with open(path, "wb") as f:
            f.write(self.head)
            for sector, data in ((mark.FIRST, first), (mark.SECOND, second), *((KERNEL[k], self.kernels[k]) for k in good)):
                f.seek(sector * 512)
                f.write(data)
            f.truncate(512 << 20)
        return path


def blocks(path):
    with open(path, "rb") as f:
        out = []
        for sector in mark.FIRST, mark.SECOND:
            f.seek(sector * 512)
            out.append(f.read(512))
        return out


def run(uboot, path, stop, fault=""):
    """Starts the card until the console has `stop`, and pulls the plug at once. Returns the console."""
    console = path + ".console"
    open(console, "w").close()
    machine = subprocess.Popen(QEMU + ["-serial", "file:" + console, "-kernel", uboot, *DRIVE[:-1], DRIVE[-1] + (fault or "file,file.filename=") + path],
                               stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    begin, text = time.time(), ""
    try:
        while time.time() - begin < 60 and machine.poll() is None and not re.search(stop, text):
            time.sleep(0.05)
            with open(console, errors="replace") as f:
                text = f.read()
    finally:
        machine.kill()
        machine.wait()
    with open(console, errors="replace") as f:
        return f.read()


def started(text):
    """What the kernel itself says about the start"""
    if "gluur: nothing starts" in text:
        return None
    line = re.search(r"Kernel command line: (.*)", text)
    if not line:
        return "no kernel"
    words = line.group(1).split()
    values = dict(w.split("=", 1) for w in words if "=" in w)
    system, how = values.get("gluur.system"), values.get("gluur.start")
    names = re.findall(r"Description:  system ([ab])", text)
    if not names or names[-1] != system or values.get("root") != "/dev/mmcblk0p%d" % ROOT.get(system, 0):
        return "kernel of %s with %s" % (names, line.group(1))
    if values.get("panic") != "10" or "ro" not in words or "rootwait" not in words or "rw" in words or values.get("console") != CONSOLE:
        return "wrong command line: " + line.group(1)
    return system, how


def commands(path):
    with open(path, "rb") as f:
        data = f.read()
    at = data.index(b"B3MA") - 4  # its head has 32 bytes
    loader = lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(data[at + 32:])
    found = re.findall(rb"\0((?:bootcmd|loadenvcmd|sdboot|sdbootauto|othbootargs|consoledev|uImage_addr|sddev|root)=[^\0]+)", loader.replace(b"\0", b"\0\0"))
    if len(found) != 9:
        sys.exit("FAIL: %d of 9 commands" % len(found))
    print(b"\n".join(found).decode())


def main():
    if sys.argv[1:2] == ["commands"] and len(sys.argv) == 3:
        return commands(sys.argv[2])
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    uboot, linux, release, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    dtb = os.path.join(work, "machine.dtb")
    subprocess.run(QEMU + ["-machine", "dumpdtb=" + dtb], check=True, stderr=subprocess.DEVNULL)
    kernels = {}
    for name in "ab":
        with open(release, "rb") as f:
            tree = fit.nodes(f.read())
        with open(linux, "rb") as f:
            tree["/images/kernel-1"]["data"] = f.read()
        with open(dtb, "rb") as f:
            tree["/images/fdt-sg2002_licheervnano_sd"]["data"] = f.read()
        tree["/images/kernel-1"]["description"] = b"system %s\0" % name.encode()
        kernels[name] = common.write_fit(tree)
        assert len(kernels[name]) <= 16 << 20
    check(uboot, work, kernels)


def check(uboot, work, kernels):
    """All cases, with these two kernels. The tests of other images use it too."""
    loud, quiet = Card(work, kernels, LOUD), Card(work, kernels)
    stop = r"Kernel command line: .*\n|gluur: nothing starts"
    counter = itertools.count()

    def case(what, first, second, good="ab", again=1):
        path = loud.make("card%d" % next(counter), first, second, good)
        want, after = expected(first, second, good)
        text = run(uboot, path, stop)
        got, now = started(text), blocks(path)
        if got != want or [mark.unpack(b) for b in now] != [mark.unpack(b) for b in after] or (mark.unpack(first) == mark.unpack(after[0]) and now[0] != first):
            return "%s: started %s instead of %s, mark %s instead of %s\n%s" % (what, got, want, [mark.unpack(b) for b in now], [mark.unpack(b) for b in after], text[-1500:])
        # The plug was pulled while that kernel started. The next start never tries again.
        for _ in range(again):
            want, after = expected(*now, good)
            got = started(run(uboot, path, stop))
            if got != want or (want and want[1] == "trial") or blocks(path) != now:
                return "%s, then again: %s instead of %s, mark %s" % (what, got, want, [mark.unpack(b) for b in blocks(path)])
        os.remove(path)
        os.remove(path + ".console")

    def write_fails():
        """The card does not take the mark: the kept system starts, each time."""
        for first, second in ((mark.pack(7, "a", False), mark.pack(8, "a", True)), (mark.pack(8, "b", True), mark.pack(7, "b", False))):
            path = loud.make("card%d" % next(counter), first, second, "ab")
            keep = mark.unpack(first)[1]
            for _ in range(2):
                text = run(uboot, path, stop, "blkdebug,file.inject-error.0.event=none,file.inject-error.0.iotype=write,file.inject-error.0.errno=5,file.image.filename=")
                if started(text) != (keep, "kept") or blocks(path) != [first, second]:
                    return "write error: started %s, mark %s\n%s" % (started(text), blocks(path) == [first, second], text[-1500:])
            os.remove(path)

    def torn():
        """The plug was pulled while U-Boot wrote its copy: any mix of old and new bytes"""
        old, new = mark.pack(7, "a", False), mark.pack(8, "a", True)
        path = loud.make("card%d" % next(counter), old, new, "ab")
        run(uboot, path, "gluur: b trial")
        written = blocks(path)[0]
        if mark.unpack(written) != (9, "a", False):
            return "not written: %r" % written
        for at in range(1, 80, 6):
            mixed = written[:at] + old[at:]
            wrong = case("torn at %d" % at, mixed, new, again=0)
            if wrong:
                return wrong
        os.remove(path)

    def silent():
        """With the command line of the card and nothing added"""
        path = quiet.make("card%d" % next(counter), mark.pack(1, "a", False), mark.pack(1, "a", False), "ab")
        text = run(uboot, path, stop)
        if "gluur: a kept" not in text or started(text) != ("a", "kept") or " loglevel=%s " % LEVEL not in text:
            return "with the usual command line: " + text[-1500:]
        os.remove(path)

    state = [(k, o) for k in "ab" for o in (False, True)]
    todo = [(write_fails,), (torn,), (silent,)]
    for low, high in itertools.product(state, state):
        for n in ((9, 10), (10, 9), (0xff, 0x100), (0x100, 0xff)):
            todo.append((case, "%s" % (((n[0],) + low, (n[1],) + high),), mark.pack(n[0], *low), mark.pack(n[1], *high)))
    for one in state:
        good = mark.pack(5, *one)
        todo += [(case, "same number %s" % (one,), good, good), (case, "second damaged %s" % (one,), good, BAD), (case, "first damaged %s" % (one,), BAD, good),
                 (case, "second empty %s" % (one,), good, bytes(512))]
        for systems in "a", "b", "":
            todo.append((case, "%s, only kernel %r" % (one, systems), good, mark.pack(4, "a", False), systems))
    todo += [(case, "both damaged", BAD, BAD), (case, "both empty", bytes(512), bytes(512)), (case, "both damaged, only kernel b", BAD, BAD, "b")]
    for text in (b"gluur_mark=2\0gluur_n=0x9\0gluur_keep=b\0gluur_once=no\0", b"gluur_n=0x9\0gluur_keep=b\0gluur_once=no\0", b"gluur_mark=1\0gluur_n=0x0\0gluur_keep=b\0",
                 b"gluur_mark=1\0gluur_keep=b\0gluur_once=no\0", b"gluur_mark=1\0gluur_n=0x9\0gluur_keep=c\0gluur_once=yes\0", b"gluur_mark=1\0gluur_n=0x9\0gluur_once=yes\0",
                 b"gluur_mark=1\0gluur_n=0x9\0gluur_keep=b\0", b"gluur_mark=1\0gluur_n=0x9\0gluur_keep=b\0gluur_once=perhaps\0", b"sdboot=reset\0gluur_mark=1\0gluur_n=0x9\0gluur_keep=b\0gluur_once=no\0"):
        data = text.ljust(508, b"\0")
        odd = struct.pack("<I", common.crc32(data)) + data
        todo += [(case, "%r first" % text, odd, mark.pack(3, "a", True)), (case, "%r second" % text, mark.pack(3, "a", False), odd)]
    broken = bytearray(kernels["b"])
    broken[IN_KERNEL] ^= 1
    damaged = Card(work, {"a": kernels["a"], "b": bytes(broken)}, LOUD)

    def bit():
        """One wrong bit in the kernel on trial: the kept one starts at once."""
        path = damaged.make("card%d" % next(counter), mark.pack(2, "a", True), mark.pack(1, "a", False), "ab")
        text = run(uboot, path, stop)
        if started(text) != ("a", "kept") or "gluur: b trial" not in text:
            return "damaged kernel: %s\n%s" % (started(text), text[-1500:])
        os.remove(path)
    todo.append((bit,))
    begin, wrong = time.time(), []
    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("JOBS", "4"))) as pool:
        for answer in pool.map(lambda t: t[0](*t[1:]), todo):
            if answer:
                wrong.append(answer)
                print("FAIL: " + answer, flush=True)
    if wrong:
        sys.exit("FAIL: %d of %d" % (len(wrong), len(todo)))
    print("ok: %d states of the mark, kernels and card; each started what it should [%d s]" % (len(todo), time.time() - begin))


if __name__ == "__main__":
    main()
