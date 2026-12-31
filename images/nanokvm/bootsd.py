# SPDX-License-Identifier: BSD-3-Clause
"""Checks what the boot chain of the SG2002 needs in boot.sd, a U-Boot image."""
import gzip
import re
import struct

import cpio
import fit
import kernel_file

CONFIG = "config-sg2002_licheervnano_sd"
LOAD = 0x82800000  # the packed kernel, behind boot.sd
KERNEL = 0x80200000
BUFFER = 0x81800000  # where U-Boot loads boot.sd: the kernel must end before
MAX_SIZE = 16 << 20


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
    if kernel["compression"].rstrip(b"\0") != b"none" or not kernel_file.is_packed(data) or int.from_bytes(data[40:48], "little") != KERNEL:
        raise fit.Error("the kernel has not our loader")
    try:
        data = kernel_file.unpack(data)
    except kernel_file.Error as e:
        raise fit.Error(str(e)) from None
    if data[0x38:0x3c] != b"RSC\x05":
        raise fit.Error("the kernel is not a riscv Image")
    in_memory, = struct.unpack_from("<Q", data, 16)
    if KERNEL + max(in_memory, len(data)) > BUFFER:
        raise fit.Error("the kernel needs %d bytes and would overwrite boot.sd" % in_memory)
    release = re.search(rb"Linux version (\d\S+) \(", data)
    if not release:
        raise fit.Error("no kernel release found")

    # Without an /init in the ramdisk, the kernel mounts root= itself. That is a different partition for each of the two systems.
    ramdisk = image("ramdisk")["data"]
    if ramdisk[:2] == b"\x1f\x8b":
        ramdisk = gzip.decompress(ramdisk)
    files = cpio.read(ramdisk)
    if "dev/console" not in files:
        raise fit.Error("the ramdisk has no /dev/console, or is damaged")
    if "init" in files:
        raise fit.Error("the ramdisk has an /init, so the kernel does not mount root= itself")
    return release.group(1).decode()
