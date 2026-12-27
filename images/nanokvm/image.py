# SPDX-License-Identifier: GPL-3.0-only
"""Complete system for the NanoKVM Cube, Lite and PCIe. See README.md."""
import fit
from define import MB, SECTOR, Ext4, Fat, Firmware, Image, Input

import bootsd

SETTINGS = "/etc/conf.d/gluur"

IMAGE = Image(
    title="Gluur SD card image",
    boards=("NanoKVM Cube", "NanoKVM Lite", "NanoKVM PCIe"),
    chip="sg2002",
    processor="riscv64",
    inputs=(
        Input("fip.bin", "first boot loader and U-Boot, from [`boot-sg2002`](https://github.com/gluur/boot-sg2002)",
              starts=b"CVBL01\n", kind="a boot loader for this chip", limit=1 * MB, stand_in=True),
        Input("boot.sd", "kernel, device tree and ramdisk, from the releases of [`linux-sg2002`](https://github.com/gluur/linux-sg2002/releases)"),
        Input("modules", "`modules/RELEASE/`: modules of that kernel, as in `/lib/modules`, from the same release", folder=True),
        Input("gluur-alpine-*.tar.gz", "the system, from the `alpine` repository"),
        Input("server/gluur", "the server", program=True),
        Input("nk_srtp.ko", "driver for encrypted video, if it is not in `modules/`", required=False),
        Input("coda980.bin", "other H.264 firmware than that in `firmware/`", required=False),
        Input("fw_vcodec", "more files for `/usr/share/fw_vcodec`; the same name wins over `firmware/`", required=False, folder=True),
        Input("firmware", "more files for `/lib/firmware`; the same name wins over `firmware/` of this repository", required=False, folder=True),
    ),
    firmware=(
        Firmware("fw_vcodec", to="/usr/share/fw_vcodec", inputs=("fw_vcodec", "coda980.bin")),
        Firmware("lib-firmware", to="/lib/firmware", inputs=("firmware",)),
    ),
    options=("usb-id", "authorized_keys", "flags"),
    flags={
        "no-hw-pins": "leaves GPIO 503, 505 and 451 alone",
        "no-wifi": "loads no Wi-Fi driver",
    },
    modules=("soph_sys.ko", "soph_mipi_rx.ko", "soph_vc_driver.ko", "i2c-gpio.ko", "i2c-algo-bit.ko"),
    disk=(
        # At sector 1, as on the stock card
        Fat("boot", number=1, start=SECTOR, size=32 * MB - SECTOR, label="boot", kind=0x0c, active=True),
        # Between the two others, so that the image stays small
        Fat("settings", number=3, start=32 * MB, size=16 * MB, label="GLUUR", serial=0x474c4346),
        # It never changes on the card; the data partition follows. The first start grows the file system.
        Ext4("system", number=2, start=48 * MB, size=2032 * MB, label="rootfs", filled=256 * MB),
    ),
    layout=5,
)


def prepare(b):
    try:
        release = bootsd.check(b.input("boot.sd"))
    except fit.Error as e:
        b.fail("boot.sd: %s" % e)
    if release != b.release:
        b.fail("boot.sd has kernel %s, modules/ has %s" % (release, b.release))
    b.system.unpack("gluur-alpine-*.tar.gz", b.input("gluur-alpine-*.tar.gz"))
    # An archive with one of these does not start our server.
    old = ["/kvmapp"] if "/kvmapp" in b.system else []
    old += ["gluur_server="] if "\ngluur_server=" in settings_of_server(b) else []
    if old:
        b.fail("the Alpine archive is too old, it has %s; make a new one with the alpine repository" % " and ".join(old))


def settings_of_server(b):
    return b.system.text(SETTINGS) if SETTINGS in b.system else ""


def assemble(b):
    system = b.system
    b.add_modules()
    video_encryption(b)
    # Some builds of the AIC8800 driver look here.
    if "/usr/lib/firmware" not in system and system.is_folder("/usr/lib"):
        system.link("/usr/lib/firmware", "/lib/firmware")
    server(b)
    system.add("/etc/gluur-image", b.id.encode() + b"\n")
    system.add("/usr/share/gluur/manifest.txt", b.manifest)

    # The closed boot ROM has to find fip.bin, so that is first and in one piece.
    b.file("boot", "fip.bin", b.input("fip.bin"))
    b.file("boot", "boot.sd", b.input("boot.sd"))
    b.file("boot", "ver", b.id.encode() + b"\n")
    b.file("boot", "manifest.txt", b.manifest)
    for flag in b.flags:
        b.file("boot", flag, b"")
    if b.keys:
        b.file("boot", "authorized_keys", b.keys)
    for name in "README.txt", "gluur.toml.example":
        # Lines end as Windows wants it; other editors do not mind.
        b.file("settings", name, b.own("card/" + name).replace(b"\n", b"\r\n"))
    if not b.keys:
        b.said.append("SSH is off until the settings switch it on")


def video_encryption(b):
    inside = any(name.endswith("/nk_srtp.ko") for name in b.modules)
    if not b.has("nk_srtp.ko"):
        if not inside:
            b.warnings.append("no nk_srtp.ko: encryption in software, fewer pictures over WebRTC")
        return
    if inside:
        b.fail("nk_srtp.ko is in modules/ and beside it; keep one")
    b.check_module("nk_srtp.ko", b.input("nk_srtp.ko"))
    b.system.add("/lib/modules/%s/extra/nk_srtp.ko" % b.release, b.input("nk_srtp.ko"))


def server(b):
    b.system.add("/usr/bin/gluur", b.input("server/gluur"), 0o755)
    settings, empty = settings_of_server(b), "\ngluur_usb_id=\n"
    if settings.count(empty) != 1:
        b.fail("the archive needs one empty gluur_usb_id= in %s; the number comes from the input usb-id" % SETTINGS)
    b.system[SETTINGS] = b.system[SETTINGS][0], settings.replace(empty, "\ngluur_usb_id=%s\n" % b.usb_id).encode()
