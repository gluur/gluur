# SPDX-License-Identifier: BSD-3-Clause
"""Complete system for the NanoKVM Cube and PCIe. See README.md. The image for the Lite is made from this one."""
import fit
from define import MB, SECTOR, Empty, Extended, Fat, Firmware, Image, Input, Raw, Squash

import bootsd
import mark

SETTINGS = "/etc/conf.d/gluur"
DATE = "/usr/share/gluur/date"
# Both copies: system a starts.
FIRST_MARK = mark.pack(1, "a", False).ljust((mark.SECOND - mark.FIRST) * SECTOR, b"\0") + mark.pack(2, "a", False)

IMAGE = Image(
    title="Gluur SD card image",
    boards=("NanoKVM Cube", "NanoKVM PCIe"),
    chip="sg2002",
    processor="riscv64",
    inputs=(
        Input("boot.sd", "kernel, device tree and ramdisk, by `tools/kernel.py` from `soc/sg200x`"),
        Input("modules", "`modules/RELEASE/`: modules of that kernel, as in `/lib/modules`, from the same build", folder=True),
        Input("gluur-alpine-*.tar.gz", "the system, from the `alpine` repository"),
        Input("server/gluur", "the server", program=True),
        Input("licences", "the licences of the parts of the server, kernel and firmware, for `/usr/share/licenses/gluur`", required=False, folder=True),
        Input("nk_srtp.ko", "driver for encrypted video, if it is not in `modules/`", required=False),
        Input("fip.bin", "another boot loader than that in `firmware/`", required=False,
              starts=b"CVBL01\n", kind="a boot loader for this chip", limit=1 * MB),
        Input("coda980.bin", "other H.264 firmware than that in `firmware/`", required=False),
        Input("fw_vcodec", "more files for `/usr/share/fw_vcodec`; the same name wins over `firmware/`", required=False, folder=True),
        Input("firmware", "more files for `/lib/firmware`; the same name wins over `firmware/` of this repository", required=False, folder=True),
    ),
    firmware=(
        Firmware("fip.bin", inputs=("fip.bin",)),
        Firmware("fw_vcodec", to="/usr/share/fw_vcodec", inputs=("fw_vcodec", "coda980.bin")),
        Firmware("lib-firmware", to="/lib/firmware", inputs=("firmware",)),
    ),
    options=("usb-id", "authorized_keys", "flags"),
    boot=("fip.bin",),
    flags={
        "no-hw-pins": "leaves GPIO 503, 505 and 451 alone",
        "no-wifi": "loads no Wi-Fi driver",
    },
    modules=("soph_sys.ko", "soph_mipi_rx.ko", "soph_vc_driver.ko", "i2c-gpio.ko", "i2c-algo-bit.ko"),
    disk=(
        # At sector 1, as on the stock card
        Fat("boot", number=1, start=SECTOR, size=32 * MB - SECTOR, label="boot", kind=0x0c, active=True),
        Fat("settings", number=3, start=32 * MB, size=16 * MB, label="GLUUR", serial=0x474c4346),
        # Which system starts: two copies, at 48 MB and 48.5 MB. card/uEnv.txt reads them.
        Raw("mark", start=mark.FIRST * SECTOR, size=MB),
        Squash("system", number=2, start=49 * MB, size=256 * MB),
        # An update writes the second kernel and the second system. The device makes partition 8, for what changes, and 9, /data, at its
        # first start: gluur-state and gluur-data in the `alpine` repository. All these places are also in the server.
        Extended("more", number=4, start=305 * MB, size=1313 * MB),
        Raw("kernel", number=5, start=306 * MB, size=16 * MB),
        Empty("second kernel", number=6, start=322 * MB, size=16 * MB, cleared=MB),
        Empty("second system", number=7, start=338 * MB, size=256 * MB),
    ),
    layout=6,
    update=("kernel", "system"),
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
    old += ["no gluur-state"] if "/etc/init.d/gluur-state" not in b.system else []
    if old:
        b.fail("the Alpine archive is too old, it has %s; make a new one with the alpine repository" % " and ".join(old))


def settings_of_server(b):
    return b.system.text(SETTINGS) if SETTINGS in b.system else ""


def boot_commands(b, screen):
    """card/uEnv.txt with the display of the device. U-Boot takes the file up to a zero byte, or what is behind it in memory."""
    text, line = b.own("card/uEnv.txt"), b"\ngluur_screen=auto\n"
    if text.count(line) != 1:
        b.fail("card/uEnv.txt needs one line gluur_screen=auto")
    return text.replace(line, b"\ngluur_screen=%s\n" % screen.encode()) + b"\0"


def assemble(b, screen="auto"):
    """screen: the display for the boot loader. With auto it looks for one, with none it touches no pin."""
    system = b.system
    b.add_modules()
    video_encryption(b)
    # Some builds of the AIC8800 driver look here.
    if "/usr/lib/firmware" not in system and system.is_folder("/usr/lib"):
        system.link("/usr/lib/firmware", "/lib/firmware")
    server(b)
    describe(b)
    system.add("/usr/share/licenses/gluur/boot-loader.txt", b.licence("LICENSE.fip.bin"))

    # The closed boot ROM has to find fip.bin, so that is first and in one piece.
    b.file("boot", "fip.bin", b.firmware("fip.bin"))
    b.put("kernel", b.input("boot.sd"))
    b.put("mark", FIRST_MARK)
    b.file("boot", "uEnv.txt", boot_commands(b, screen))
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
        b.said.append("SSH is off until somebody switches it on")


def describe(b):
    """What the system says about itself, and the licences. Other images use it too."""
    system = b.system
    system.add("/etc/gluur-image", b.system_id.encode() + b"\n")
    system.add("/etc/gluur-system-version", b.version.encode() + b"\n")  # the server and an update compare it
    # The clock of the device never starts earlier. The archive has the date of its own repository.
    other = b.system.text(DATE).strip() if DATE in b.system else "0"
    system.add(DATE, b"%d\n" % max(b.date, int(other)))
    system.add("/usr/share/gluur/manifest.txt", b.system_manifest)
    if b.has("licences"):
        for name, data in b.input("licences").items():
            system.add("/usr/share/licenses/gluur/" + name, data)
    else:
        b.warnings.append("no licences/: the licence texts of the server must go along with the image")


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
