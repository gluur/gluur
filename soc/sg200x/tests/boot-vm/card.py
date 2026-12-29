#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The commands of the card for the display and for the USB drive, in QEMU: card.py FOLDER QEMU DATA. For boot-vm.sh, after start.py.

QEMU has no display, no button and no USB port of the device side. gluur.c says what it would do there. The states of the mark are the
work of uboot.py in images/nanokvm/tests."""
import concurrent.futures
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..", "..", "..", "..")
sys.path[:0] = [os.path.join(TOP, "lib"), os.path.join(TOP, "images", "nanokvm")]
import disk  # noqa: E402
import fat16  # noqa: E402
import image  # noqa: E402
import mark  # noqa: E402
from define import Fat  # noqa: E402

folder, qemu, data = sys.argv[1:]
os.chdir(folder)
MACHINE = [qemu, "-L", data] + "-M virt -cpu thead-c906 -m 512 -smp 1 -display none -monitor none -no-reboot -kernel uboot/u-boot.bin".split()
KERNEL = {"a": 0x99000, "b": 0xa1000}
END = r"gluur: kernel started\n(?:gluur: .*\n)+|gluur: the drive is open.*\n|gluur: nothing starts\n"
TIMED = r"gluur: test ends.*\n"
NO_WRITES = "blkdebug,file.inject-error.0.event=none,file.inject-error.0.iotype=write,file.inject-error.0.errno=5,file.image.filename="


class CARD:
    """What image.py needs of the builder for the file with the commands"""

    @staticmethod
    def own(name):
        with open(os.path.join(TOP, "images", "nanokvm", name), "rb") as f:
            return f.read()


with open("boot.sd", "rb") as f:
    BOOT = f.read()


def blocks(path):
    with open(path, "rb") as f:
        data = f.read()
    return [data[at:at + 512] for at in range(0, len(data), 512)]


def make(name, settings, files, copies, screen, systems="ab"):
    script = image.boot_commands(CARD, screen)[:-1]
    part = Fat("boot", number=1, start=512, size=65535 * 512, label="boot", kind=0x0c, active=True)
    content = [("uEnv.txt", script + settings + b"\0"), ("keep.txt", b"keep this" * 5000), *files]
    with open(name, "wb") as f:
        f.write(disk.table([part], bytes(20)) + fat16.make(65535, "boot", content)[0])
        places = [(KERNEL[s], BOOT) for s in systems] + list(zip((mark.FIRST, mark.SECOND), copies))
        for sector, block in places:
            f.seek(sector * 512)
            f.write(block)
        f.truncate(512 << 20)


def start(name, writes=True, end=END):
    """The text on the serial line up to the first end, without colours"""
    drive = "id=card,if=none,format=raw,file.driver=" + ("file,file.filename=" if writes else NO_WRITES) + name
    with open(name + ".text", "wb") as out:
        machine = subprocess.Popen(MACHINE + ["-serial", "stdio", "-device", "sdhci-pci", "-device", "sd-card,drive=card", "-drive", drive],
                                   stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
    begin, text = time.time(), ""
    try:
        while time.time() - begin < 40 and not re.search(end, text):
            gone = machine.poll() is not None
            time.sleep(0.05)
            with open(name + ".text", errors="replace") as f:
                text = f.read().replace("\r", "")
            if gone:
                break
    finally:
        machine.kill()
        machine.wait()
    return text


def said(text):
    """What happened, in order: the screens, the systems, and the end"""
    out = []
    for line in re.findall(r"^gluur: (.*)$", text, re.M):
        if line.startswith("show "):
            out.append(line[5:])
        elif re.match("[ab] (kept|trial|other)$|the drive|no USB|usb-drive|button|nothing", line):
            out.append(line)
    return out


def state(keep="a", once=False, idle=None, old=None):
    return [mark.pack(4, keep, False, old), mark.pack(5, keep, once, idle)]


def opens(minutes):
    if not minutes:
        return "the drive is open, and does not close by itself"
    return "the drive is open, and closes after %s without use" % time_of(minutes)


def time_of(minutes):
    return "1 minute" if minutes == 1 else "%d minutes" % minutes


CUBE, PCIE, NONE, AUTO = "cube", "pcie", "none", "auto"
FILE = [("usb-drive", b"")]
DISPLAY = b"test_display=1\n"
OPEN = opens(5)
CASES = (
    # name, more settings, files, mark, display of the image, systems, writes, what happens at the first start, and at the second
    ("no-display-named", b"", [], state(), NONE, "ab", True, ["none starting", "a kept"], None),
    ("display-missing", b"", [], state(), CUBE, "ab", True, ["cube starting", "a kept"], None),
    ("display-pcie", b"", [], state(), PCIE, "ab", True, ["pcie starting", "a kept"], None),
    ("display-there", DISPLAY, [], state(), CUBE, "ab", True, ["cube starting", "a kept"], None),
    ("find-cube", DISPLAY + b"test_found=cube\n", [], state(), AUTO, "ab", True, ["cube starting", "a kept"], None),
    ("find-pcie", b"test_found=pcie\n", [], state("a", True), AUTO, "ab", True, ["pcie starting", "pcie trial", "b trial"], ["pcie starting", "pcie previous", "a kept"]),
    ("find-none", b"test_button=4000\n", [], state(), AUTO, "ab", True, ["none starting", "a kept"], None),
    ("trial", DISPLAY, [], state("a", True), CUBE, "ab", True, ["cube starting", "cube trial", "b trial"], ["cube starting", "cube previous", "a kept"]),
    ("trial-no-kernel", b"", [], state("a", True), CUBE, "a", True, ["cube starting", "cube trial", "b trial", "cube previous", "a kept"], ["cube starting", "cube previous", "a kept"]),
    ("other", b"", [], state(), CUBE, "b", True, ["cube starting", "a kept", "cube other", "b other"], None),
    ("nothing", b"", [], state(), CUBE, "", True, ["cube starting", "a kept", "cube other", "b other", "cube nothing", "nothing starts"], None),
    ("file", b"", FILE, state(), CUBE, "ab", True, ["cube starting", OPEN], ["cube starting", "a kept"]),
    ("file-no-display", b"", [("usb-drive", b"text\n" * 9000)], state("b"), NONE, "ab", True, ["none starting", OPEN], ["none starting", "b kept"]),
    ("file-stays", b"", FILE, state(), CUBE, "ab", False, ["cube starting", "usb-drive stays", "a kept"], ["cube starting", "usb-drive stays", "a kept"]),
    ("file-no-usb", b"test_no_usb=1\n", FILE, state(), CUBE, "ab", True, ["cube starting", "no USB drive", "a kept"], ["cube starting", "a kept"]),
    ("file-no-system", b"", FILE, state(), CUBE, "", True, ["cube starting", OPEN], ["cube starting", "a kept", "cube other", "b other", "cube nothing", "nothing starts"]),
    ("page", b"", [], state("b", "usb"), CUBE, "ab", True, ["cube starting", OPEN], ["cube starting", "b kept"]),
    ("page-stays", b"", [], state("b", "usb"), CUBE, "ab", False, ["cube starting", "b kept"], ["cube starting", "b kept"]),
    ("button", b"test_button=4000\n", [], state(), CUBE, "ab", True, ["cube starting", "button", OPEN], None),
    ("button-short", b"test_button=2000\n", [], state(), CUBE, "ab", True, ["cube starting", "button", "a kept"], None),
    ("button-no-display", b"test_button=4000\n", [], state(), NONE, "ab", True, ["none starting", "a kept"], None),
    # The time without use: gluur_idle in uEnv.txt, and gluur_page_idle in the mark, which counts first
    *(("idle-%d" % m, b"gluur_idle=%d\n" % m, FILE, state(), CUBE, "ab", True, ["cube starting", opens(m)], None) for m in (0, 1, 5, 15, 60)),
    *(("idle-wrong-%d" % n, b"gluur_idle=" + text + b"\n", FILE, state(), CUBE, "ab", True, ["cube starting", opens(5)], None)
      for n, text in enumerate((b"", b"7", b"-1", b"01", b"1x", b"off", b"600"))),
    *(("mark-idle-%d" % m, b"gluur_idle=%d\n" % (1 if m != 1 else 60), FILE, state(idle=str(m)), CUBE, "ab", True, ["cube starting", opens(m)], None) for m in (0, 1, 5, 15, 60)),
    ("mark-idle-wrong", b"gluur_idle=60\n", FILE, state(idle="9"), CUBE, "ab", True, ["cube starting", opens(5)], None),
    ("mark-idle-old", b"gluur_idle=60\n", FILE, state(old="1"), CUBE, "ab", True, ["cube starting", opens(60)], None),
    ("mark-idle-first", b"", FILE, [mark.pack(6, "a", False, "15"), mark.pack(5, "a", False, "1")], CUBE, "ab", True, ["cube starting", opens(15)], None),
    ("mark-idle-damaged", b"gluur_idle=60\n", FILE, [bytes(512), b"x" + mark.pack(5, "a", False, "1")[1:]], CUBE, "ab", True, ["cube starting", opens(60)], None),
    ("mark-idle-page", b"gluur_idle=60\n", [], state("b", "usb", "15", "1"), CUBE, "ab", True, ["cube starting", opens(15)], ["cube starting", "b kept"]),
    ("mark-idle-trial", b"", [], state("a", True, "0"), CUBE, "ab", True, ["cube starting", "cube trial", "b trial"], ["cube starting", "cube previous", "a kept"]),
    *(("closes-%d" % m, b"test_clock=1000\ngluur_idle=%d\n" % m, FILE, state(), CUBE, "ab", True,
       ["cube starting", opens(m)] + (["the drive is closed, not used for " + time_of(m)] if m else []), None) for m in (0, 1, 5, 15, 60)),
)


def newest(copies):
    """gluur_page_idle in the copy of the mark that counts, or None"""
    number, block = max(((mark.unpack(c) or (0,))[0], c) for c in copies)
    found = re.search(rb"\0gluur_page_idle=([^\0]*)\0", block) if number else None
    return found and found.group(1)


def changed(name, before):
    """The sectors that are not as before. The start of the first partition holds the lists of its files."""
    return {n for n, (old, new) in enumerate(zip(before, blocks(name))) if old != new}


def case(name, settings, files, copies, screen, systems, writes, first, second):
    path = "card-" + name
    make(path, settings, files, copies, screen, systems)
    before = blocks(path)
    for n, want in enumerate((first, second)):
        if want is None:
            continue
        timed = b"test_clock" in settings
        text = start(path, writes, TIMED if timed else END)
        if said(text) != want:
            return "start %d: %s instead of %s\n%s" % (n + 1, said(text), want, text[-1200:])
        if timed:
            minutes = int(re.search(rb"gluur_idle=(\d+)", settings).group(1)) or 180
            seconds = int(re.search(r"test ends after (\d+)", text).group(1))
            if not minutes * 60 <= seconds < minutes * 60 + 30:
                return "%d seconds instead of %d minutes" % (seconds, minutes)
        now = blocks(path)
        if newest(copies) != newest([now[mark.FIRST], now[mark.SECOND]]):
            return "start %d: the time in the mark was %s, and is %s" % (n + 1, newest(copies), newest([now[mark.FIRST], now[mark.SECOND]]))
        shown = "gluur.screen=" in text
        if shown != (settings.startswith(DISPLAY) and "gluur: kernel started" in text):
            return "start %d: Linux is told of a display: %s" % (n + 1, shown)
    # Only the mark, and the lists of files in the first partition. FAT16 has two tables of up to 256 sectors and 32 for the names.
    allowed = {mark.FIRST, mark.SECOND} if b"\0gluur_once=yes\0" in copies[1] or b"\0gluur_once=usb\0" in copies[1] else set()
    if files:
        allowed |= set(range(1, 1 + 1 + 2 * 256 + 32 + 32))
    wrong = changed(path, before) - (allowed if writes else set())
    if wrong:
        return "sectors %s changed" % sorted(wrong)[:10]
    os.remove(path)
    return None


begin, bad = time.time(), 0
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    for one, answer in zip(CASES, pool.map(lambda c: case(*c), CASES)):
        if answer:
            bad += 1
            print("FAIL %s: %s" % (one[0], answer))
if bad:
    sys.exit(1)
print("%d cards start as they should, with the display and the USB drive [%d s]" % (len(CASES), time.time() - begin))
