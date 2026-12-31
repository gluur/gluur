#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Does card/uenv.txt start the right system? Runs its commands in the U-Boot of the board in QEMU, with every state of the mark and with faults.

    images/luckfox-picokvm/tests/uboot.py UBOOT WORK

UBOOT is from uboot.sh. CC=COMMAND and OBJCOPY=COMMAND are a compiler for 32-bit ARM; QEMU=COMMAND and JOBS=NUMBER are possible.

The states are those of images/nanokvm/tests/uboot.py. A small program takes the place of Linux: standin.c. This proves the commands, and that U-Boot
loads the kernel in the form of soc/rv1106/kernel/boot.its. It proves nothing about the driver of the eMMC and of the card. The machine of QEMU
has one card, which is mmc 0 here.
"""
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, "..", "..", "..")
sys.path[:0] = [os.path.join(TOP, "images", "nanokvm", "tests")]
import uboot as base  # noqa: E402

BOARD = "picokvm"
# U-Boot adds the command line and the size of the memory.
TREE = b'/dts-v1/; / { #address-cells = <2>; #size-cells = <2>; chosen { }; cpus { #address-cells = <1>; #size-cells = <0>; cpu@0 { device_type = "cpu"; reg = <0>; }; }; memory@80000000 { device_type = "memory"; reg = <0 0x80000000 0 0x20000000>; }; };'


def kernel(work, name):
    """A file as soc/rv1106/kernel/boot.its makes it, with the stand-in in the place of Linux"""
    folder = os.path.join(work, "kernel-" + name)
    os.makedirs(folder, exist_ok=True)
    cc = os.environ.get("CC", "arm-linux-gnueabihf-gcc").split()
    subprocess.run([*cc, "-Os", "-Wall", "-Werror", "-march=armv7-a", "-mfloat-abi=soft", "-marm", "-ffreestanding", "-fno-pic", "-nostdlib", "-static",
                    "-Wl,-N,--build-id=none,-Ttext=0x81000000", "-fno-toplevel-reorder",
                    '-DSYSTEM="%s"' % name, os.path.join(HERE, "standin.c"), "-o", os.path.join(folder, "standin")], check=True)
    subprocess.run([os.environ.get("OBJCOPY", "arm-linux-gnueabihf-objcopy"), "-O", "binary", "standin", "zImage"], cwd=folder, check=True)
    with open(os.path.join(TOP, "soc", "rv1106", "kernel", "boot.its")) as f:
        its = f.read()
    its = its.replace("@RELEASE@", "0")
    its, count = re.subn(r"<0x0100", "<0x8100", its)  # its memory begins there
    if count != 2:
        sys.exit("FAIL: boot.its has no address 0x01000000")
    for tree in re.findall(r'"([^"]+\.dtb)"', its):
        subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", os.path.join(folder, tree)], input=TREE, check=True, stderr=subprocess.DEVNULL)
    with open(os.path.join(folder, "boot.its"), "w") as f:
        f.write(its)
    subprocess.run(["mkimage", "-f", "boot.its", "boot.fit"], cwd=folder, check=True, stdout=subprocess.DEVNULL)
    with open(os.path.join(folder, "boot.fit"), "rb") as f:
        return f.read()


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    program, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    base.QEMU = os.environ.get("QEMU", "qemu-system-arm").split() + "-M vexpress-a15 -m 512 -display none -monitor none -no-reboot -net none".split()
    base.DRIVE = "-drive", "if=sd,format=raw,file.driver="
    base.CONSOLE, base.FILE = "ttyS2,115200", "uenv.txt"
    base.IN_KERNEL = 0x140
    with open(os.path.join(HERE, "..", "card", "uenv.txt"), "rb") as f:
        base.SCRIPT = f.read().replace(b"@BOARD@", BOARD.encode())
    # The memory of this machine begins at 0x80000000.
    for there, here in (b"gluur_memory=02008000", b"gluur_memory=82008000"), (b"gluur_tree=0a000000", b"gluur_tree=8a000000"), \
            (b"gluur_watch=mw.l ff5a0004 e;mw.l ff5a000c 76;mw.l ff5a0000 1", b"gluur_watch=echo watchdog"):
        if there not in base.SCRIPT:
            sys.exit("FAIL: uenv.txt has no %s" % there.decode())
        base.SCRIPT = base.SCRIPT.replace(there, here)
    # The machine needs seconds to read the whole place of a kernel. That is done once, in the case with the usual command line.
    load = re.search(rb"(?m)^gluur_load=.*\n", base.SCRIPT).group(0)
    if [int(n, 16) for n in re.findall(rb"mmc read \S+ \S+ (\w+);", load)] != [0x1000, 0x1000, 0x6000]:
        sys.exit("FAIL: uenv.txt does not read 8000 sectors")
    short = b"gluur_load=setenv gluur_got 0;if mmc read ${gluur_memory} ${gluur_at} 80;then setenv gluur_got 1;fi\n"
    base.LOUD = b"gluur_more=loglevel=8\n" + short
    base.check(program, work, {name: kernel(work, name) for name in "ab"})


if __name__ == "__main__":
    main()
