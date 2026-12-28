# SPDX-License-Identifier: BSD-3-Clause
"""Test card for the Luckfox PicoKVM. See README.md."""
import gzip

import cpio
import rockchip
from define import KB, MB, SECTOR, Fat, Firmware, Image, Input, Raw

MEMORY = "rv1106_ddr_924MHz_v1.16.bin"
TREE = b"\xd0\x0d\xfe\xed"

IMAGE = Image(
    title="Gluur test card",
    boards=("Luckfox PicoKVM",),
    chip="rv1106",
    processor="armv7",
    inputs=(
        Input("spl.bin", "first stage of U-Boot (`spl/u-boot-spl.bin`)", limit=160 * KB),
        Input("u-boot.itb", "U-Boot with its device tree. It starts `zimage`, `board.dtb` and `initrd.gz` from the first partition",
              starts=TREE, kind="a U-Boot image"),
        Input("zimage", "the kernel", starts=b"\x18\x28\x6f\x01", at=36, kind="a kernel for 32-bit ARM"),
        Input("board.dtb", "device tree of the PicoKVM", starts=TREE, kind="a device tree"),
        Input("gluur,st7789v.bin", "commands that start the display, made by `firmware/make-st7789v.py` in `gluur/linux-rv1106`", limit=4 * KB,
              starts=b"MIPI DBI", kind="a list of commands for a display"),
        Input("modules", "`modules/RELEASE/`: modules of that kernel", folder=True),
        Input("busybox", "BusyBox, linked statically", program=True, static=True),
        Input("server/gluur", "the Gluur server, linked statically", program=True, static=True),
    ),
    firmware=(Firmware(MEMORY),),
    options=("usb-id",),
    disk=(
        Raw("first stage", start=rockchip.START, size=8 * MB - rockchip.START),
        # The first stage looks here if there is no partition with the name "uboot".
        Raw("U-Boot", start=8 * MB, size=8 * MB),
        Fat("card", number=1, start=16 * MB, size=65528 * SECTOR, label="GLUUR"),
    ),
    notes=("After the start there are files report-1.txt to report-4.txt here.", "They contain the network address of the device."),
    warning="only for tests; this image has never started on a real board",
)


def assemble(b):
    if b"luckfox,picokvm" not in b.input("board.dtb"):
        b.fail("board.dtb is not the device tree of the PicoKVM")
    b.put("first stage", rockchip.first_stage(b.firmware(MEMORY), b.input("spl.bin")))
    b.put("U-Boot", b.input("u-boot.itb"))

    # The whole system is in memory.
    system = b.system
    for folder in "dev", "proc", "sys", "etc", "tmp", "bin":
        system.folder("/" + folder)
    system.add("/bin/busybox", b.input("busybox"), 0o755)
    system.add("/gluur", b.input("server/gluur"), 0o755)
    system.add("/init", b.own("init"), 0o755)
    system.add("/etc/udhcpc", b.own("udhcpc"), 0o755)
    system.add("/etc/passwd", b"root:x:0:0::/:/bin/sh\n")
    system.add("/version", b.version.encode() + b"\n")
    system.add("/usb-id", b.usb_id.encode())
    b.add_modules()
    system.add("/lib/firmware/gluur,st7789v.bin", b.input("gluur,st7789v.bin"))

    b.file("card", "zimage", b.input("zimage"))
    b.file("card", "board.dtb", b.input("board.dtb"))
    b.file("card", "initrd.gz", gzip.compress(cpio.write(system), 9, mtime=0))
    # The system writes only to a partition with this file.
    b.file("card", "gluur-test-card", b.version.encode() + b"\n")
    b.file("card", "manifest.txt", b.manifest)
    b.file("card", "rockchip-licence.txt", b.licence("LICENSE.rockchip"))
