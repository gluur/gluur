#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Starts cards in QEMU: start.py FOLDER QEMU DATA. For boot-vm.sh, which fills FOLDER."""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "lib"))
import disk  # noqa: E402
import fat16  # noqa: E402
from define import Fat  # noqa: E402

folder, qemu, data = sys.argv[1:]
os.chdir(folder)
MACHINE = [qemu, "-L", data] + "-M virt -cpu thead-c906 -m 512 -smp 1 -display none -monitor none -no-reboot".split()


def read(name):
    with open(name, "rb") as f:
        return f.read()


def start(name, files):
    """The text on the serial line, when the card NAME has these files"""
    part = Fat("boot", number=1, start=512, size=65535 * 512, label="boot", kind=0x0c, active=True)
    with open(name, "wb") as f:
        f.write(disk.table([part], bytes(20)) + fat16.make(65535, "boot", files)[0])
        f.truncate(64 << 20)
    try:
        done = subprocess.run(MACHINE + ["-kernel", "uboot/u-boot.bin", "-serial", "stdio", "-device", "sdhci-pci",
                                         "-device", "sd-card,drive=card", "-drive", "id=card,if=none,format=raw,file=" + name],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20).stdout
    except subprocess.TimeoutExpired as late:
        done = late.stdout or b""
    text = done.decode(errors="replace").replace("\r", "")
    with open(name + ".text", "w") as f:
        f.write(text)
    return text


subprocess.run(MACHINE + ["-machine", "dumpdtb=board.dtb"], check=True, stderr=subprocess.DEVNULL)
subprocess.run(["mkimage", "-f", "boot.its", "boot.sd"], check=True, stdout=subprocess.DEVNULL)
boot = read("boot.sd")
broken = bytearray(boot)
broken[boot.index(read("kernel")) + 100] ^= 1

ROOT, SETTING = "root=/dev/mmcblk0p2 rootwait rw", b"othbootargs=release loglevel=7\n\0"
CASES = (
    # name, files on the card, what must be there, what must not be there
    ("card", [("boot.sd", boot)], ("U-Boot 2021.10", "gluur: kernel started", ROOT, "console=ttyS0,115200", "loglevel=0"), ()),
    ("settings", [("boot.sd", boot), ("uEnv.txt", SETTING)], ("gluur: kernel started", ROOT, "loglevel=7"), ("loglevel=0",)),
    ("broken", [("boot.sd", bytes(broken))], ("Bad Data Hash",), ("gluur: kernel started",)),
    ("empty", [], ("U-Boot 2021.10",), ("gluur: kernel started",)),
)
# The kernel of the package itself, from our loader to its first lines, with the device tree of QEMU
if os.path.exists("linux/kernel"):
    shutil.copy("board.dtb", "linux/")
    subprocess.run(["mkimage", "-f", "boot.its", "boot.sd"], cwd="linux", check=True, stdout=subprocess.DEVNULL)
    CASES += (("packed", [("boot.sd", read("linux/boot.sd")), ("uEnv.txt", b"othbootargs=earlycon=sbi loglevel=7\n\0")],
               ("Linux version ", "Kernel command line: " + ROOT), ("Bad Data Hash",)),)
bad = 0
for name, files, there, absent in CASES:
    text = start(name, files)
    wrong = ["no %r" % w for w in there if w not in text] + ["%r" % w for w in absent if w in text]
    if wrong:
        bad = 1
        print("FAIL %s: %s\n%s" % (name, ", ".join(wrong), text[-1500:]))
if bad:
    sys.exit(1)
print("%d cards start as they should" % len(CASES))
