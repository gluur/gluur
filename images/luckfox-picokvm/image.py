# SPDX-License-Identifier: BSD-3-Clause
"""Complete system for the JetKVM and the Luckfox PicoKVM, for the eMMC or a card. See README.md. The boot loader finds out which board it is."""
import define
import fit
import rockchip
from define import KB, MB, Fat, Firmware, Image, Input, Raw

import bootfit

# From 32 MB on, the disk is the same as that of a NanoKVM: the places are in the server and in the `alpine` repository.
NANOKVM = define.load("nanokvm")
MEMORY = "rv1106_ddr_924MHz_v1.16.bin"
# The names of the boards in boot.fit. If the boot loader does not find a JetKVM, it is the usual one. The image `jetkvm` is this one with another name.
BOARDS = "jetkvm", "picokvm"
USUAL = "picokvm"

IMAGE = Image(
    title="Gluur image",
    boards=("JetKVM", "Luckfox PicoKVM"),
    chip="rv1106",
    processor="armv7",
    inputs=(
        Input("spl.bin", "first stage of U-Boot, from `soc/build.sh rv1106 boot`", limit=160 * KB),
        Input("u-boot.itb", "U-Boot, from the same build", starts=rockchip.TREE, kind="a U-Boot image"),
        Input("boot.fit", "kernel and device trees, from `soc/build.sh rv1106 all`"),
        Input("gluur,st7789v.bin", "commands that start the display, from the same build", limit=4 * KB,
              starts=b"MIPI DBI", kind="a list of commands for a display"),
        Input("modules", "`modules/RELEASE/`: modules of that kernel, as in `/lib/modules`, from the same build", folder=True),
        Input("gluur-alpine-*-armv7.tar.gz", "the system, from the `alpine` repository"),
        Input("server/gluur", "the server", program=True),
        Input("licences", "the licences of the parts of the server and the kernel, for `/usr/share/licenses/gluur`; all three files for a release", required=False, folder=True),
    ),
    firmware=(Firmware(MEMORY),),
    options=("usb-id", "authorized_keys"),
    modules=("tc358743.ko", "rk628-csi.ko", "hdmi-bridge-prober.ko", "phy-rockchip-inno-csidphy.ko", "dw-mipi-csi2rx.ko", "rockchip-cif.ko", "rockchip-vepu540c.ko", "rockchip-rga.ko",
             "rk3_crypto.ko", "panel-mipi-dbi.ko"),
    disk=(
        Raw("first stage", start=rockchip.START, size=8 * MB - rockchip.START),
        # The first stage looks here if there is no partition with the name "uboot".
        Raw("U-Boot", start=8 * MB, size=8 * MB),
        Fat("boot", number=1, start=16 * MB, size=16 * MB, label="boot", kind=0x0c, active=True),
    ) + tuple(part for part in NANOKVM.IMAGE.disk if part.name != "boot"),
    update=("kernel", "system"),
    warning="this image is in development",
)


def prepare(b):
    texts = b.input("licences") if b.has("licences") else {}
    missing = [name for name in ("server.txt", "COPYRIGHT-library.html.gz", "kernel-and-firmware.txt") if name not in texts]
    if missing:
        b.warnings.append("no release: licences/ has no " + ", ".join(missing))
    try:
        releases = {bootfit.check(b.input("boot.fit"), board) for board in BOARDS}
    except fit.Error as e:
        b.fail("boot.fit: %s" % e)
    if releases != {b.release}:
        b.fail("boot.fit has kernel %s, modules/ has %s" % (", ".join(sorted(releases)), b.release))
    b.system.unpack("gluur-alpine-*-armv7.tar.gz", b.input("gluur-alpine-*-armv7.tar.gz"))
    if "/usr/lib/gluur/rv1106" not in b.system:
        b.fail("the Alpine archive is too old, it does not know this board; make a new one with the alpine repository")


def assemble(b):
    system = b.system
    b.add_modules()
    system.add("/lib/firmware/gluur,st7789v.bin", b.input("gluur,st7789v.bin"))
    system.add("/etc/gluur-board", USUAL.encode() + b"\n")
    NANOKVM.server(b)
    NANOKVM.describe(b)
    system.add("/usr/share/licenses/gluur/rockchip.txt", b.licence("LICENSE.rockchip"))

    b.put("first stage", rockchip.first_stage(b.firmware(MEMORY), b.input("spl.bin")))
    b.put("U-Boot", b.input("u-boot.itb"))
    b.put("kernel", b.input("boot.fit"))
    b.put("mark", NANOKVM.FIRST_MARK)
    b.file("boot", "uenv.txt", b.own("card/uenv.txt").replace(b"@BOARD@", USUAL.encode()))
    b.file("boot", "ver", b.id.encode() + b"\n")
    b.file("boot", "manifest.txt", b.manifest)
    if b.keys:
        b.file("boot", "authorized_keys", b.keys)
    # macOS then leaves these two alone: no index for its search, and no list of changes.
    for part in "boot", "settings":
        b.file(part, ".metadata_never_index", b"")
        b.file(part, ".fseventsd/no_log", b"")
    with open(define.own(NANOKVM, "card/gluur.toml.example"), "rb") as f:
        example = f.read()
    for name, data in ("README.txt", b.own("card/README.txt")), ("gluur.toml.example", example):
        b.file("settings", name, data.replace(b"\n", b"\r\n"))
    if not b.keys:
        b.said.append("SSH is off until somebody switches it on")
