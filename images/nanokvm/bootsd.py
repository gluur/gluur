# SPDX-License-Identifier: GPL-3.0-only
"""Checks what the boot chain of the SG2002 needs in boot.sd, a U-Boot image."""
import gzip
import re
import struct

import cpio
import fit

CONFIG = "config-sg2002_licheervnano_sd"
LOAD = 0x80200000
BUFFER = 0x81800000  # where U-Boot loads boot.sd: the kernel must end before
MAX_SIZE = 16 << 20
ROOT = b"/dev/mmcblk0p2"


def check(blob):
    """Returns the kernel release; raises fit.Error if the board would not start."""
    if len(blob) > MAX_SIZE:
        raise fit.Error("%d bytes, U-Boot has room for %d" % (len(blob), MAX_SIZE))
    tree = fit.nodes(blob)
    config = tree.get("/configurations/" + CONFIG)
    if config is None:
        raise fit.Error("no configuration " + CONFIG)

    def image(kind):
        return tree["/images/" + config[kind].rstrip(b"\0").decode()]

    fit.verify(tree)
    kernel = image("kernel")
    for key in "load", "entry":
        if int.from_bytes(kernel[key], "big") != LOAD:
            raise fit.Error("kernel %s address is not %#x" % (key, LOAD))
    data = kernel["data"]
    if kernel["compression"].rstrip(b"\0") != b"none" or data[0x38:0x3c] != b"RSC\x05":
        raise fit.Error("the kernel is not an uncompressed riscv Image")
    in_memory, = struct.unpack_from("<Q", data, 16)
    if LOAD + in_memory > BUFFER:
        raise fit.Error("the kernel needs %d bytes and would overwrite boot.sd" % in_memory)
    release = re.search(rb"Linux version (\d\S+) \(", data)
    if not release:
        raise fit.Error("no kernel release found")

    # An /init in the ramdisk mounts the root file system by a fixed name, whatever root= says. Without one, the kernel
    # mounts root= itself, and U-Boot's command line has the same name there.
    ramdisk = image("ramdisk")["data"]
    if ramdisk[:2] == b"\x1f\x8b":
        ramdisk = gzip.decompress(ramdisk)
    files = cpio.read(ramdisk)
    if "dev/console" not in files:
        raise fit.Error("the ramdisk has no /dev/console, or is damaged")
    init = files.get("init")
    if init is not None and not re.search(rb"^mount .*" + ROOT + rb" /realroot$", init, re.M):
        raise fit.Error("the /init of the ramdisk does not mount %s" % ROOT.decode())
    return release.group(1).decode()
