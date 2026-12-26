# SPDX-License-Identifier: GPL-3.0-only
"""A small definition that works, to copy for a new device. No real board: tests/library.py builds it."""
from define import KB, MB, Fat, Image, Input, Raw

IMAGE = Image(
    title="Example",
    boards=("No real board",),
    chip="example",
    processor="arm64",
    inputs=(
        Input("boot.bin", "the boot loader", starts=b"BOOT", kind="a boot loader", limit=64 * KB),
        Input("server/gluur", "the Gluur server", program=True),
    ),
    disk=(
        Raw("boot loader", start=32 * KB, size=1 * MB),
        Fat("card", number=1, start=2 * MB, size=16 * MB, label="GLUUR"),
    ),
)


def assemble(b):
    b.put("boot loader", b.input("boot.bin"))
    b.file("card", "gluur", b.input("server/gluur"))
    b.file("card", "manifest.txt", b.manifest)
