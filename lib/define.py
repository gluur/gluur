# SPDX-License-Identifier: BSD-3-Clause
"""The words of a definition. Each folder images/DEVICE has an image.py with

    IMAGE = Image(...)       what goes in, and how the card is divided
    def assemble(b): ...     puts it together; `b` is a Build, see build.py
    def prepare(b): ...      optional: before the firmware is in b.system
    BASE = load("...")       optional: another image from which this one is made. Files that are not in this folder come from there.

PLATFORMS.md explains how to add one, and tests/example is a small one that works.
"""
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field

TOP = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SECTOR, KB, MB = 512, 1 << 10, 1 << 20
OPTIONS = {
    "usb-id": "vendor and product number of the USB device, such as `1234:abcd`, or `none` for no USB device",
    "authorized_keys": "public SSH keys that may log in as root",
    "flags": "names of flag files, separated by spaces",
}
# Every image can have this one.
PRIVATE = "private-image"


@dataclass(frozen=True)
class Input:
    """A file in INPUTS, or a folder with all files in it. The name may have a *, for exactly one file."""
    name: str
    about: str
    required: bool = True
    folder: bool = False
    starts: bytes = b""     # what stands in it, `at` bytes from its start ...
    at: int = 0
    kind: str = ""          # ... or it is not this: "a kernel for ARM"
    limit: int = 0          # most bytes
    program: bool = False   # an ELF program for the processor of the image ...
    static: bool = False    # ... that needs no other files
    stand_in: bool = False  # --test takes something else


@dataclass(frozen=True)
class Firmware:
    """A file or folder in firmware/CHIP. Its files go to the folder `to` of the system; without `to`, assemble() uses them.
    Files in one of these inputs win over those with the same name."""
    name: str
    to: str = ""
    inputs: tuple = ()


@dataclass(frozen=True)
class Raw:
    """Bytes at a fixed place: b.put(). With a number it is also a partition."""
    name: str
    start: int
    size: int
    number: int = 0
    kind: int = 0x83
    active: bool = False


@dataclass(frozen=True)
class Empty:
    """A partition for later. The image has zeros in its first `cleared` bytes, so nothing old is found there."""
    name: str
    number: int
    start: int
    size: int
    cleared: int = 0
    kind: int = 0x83
    active: bool = False


@dataclass(frozen=True)
class Extended:
    """The partition in which those with numbers from 5 lie. Their tables follow each other in its first `tables` bytes, 4 KB apart, so
    that a system can add one without a change near the others."""
    name: str
    number: int
    start: int
    size: int
    tables: int = MB
    kind: int = 0x05
    active: bool = False


@dataclass(frozen=True)
class Fat:
    """A FAT16 partition, filled with b.file()."""
    name: str
    number: int
    start: int
    size: int
    label: str
    kind: int = 0x0e
    active: bool = False
    serial: int = 0x474c5552


@dataclass(frozen=True)
class Squash:
    """A read-only partition with the files of b.system, squashfs with XZ."""
    name: str
    number: int
    start: int
    size: int
    kind: int = 0x83
    active: bool = False


@dataclass(frozen=True)
class Image:
    title: str
    boards: tuple
    chip: str               # the folder in firmware/
    processor: str          # a name in checks.PROCESSORS
    inputs: tuple
    disk: tuple
    firmware: tuple = ()
    options: tuple = ()     # names in OPTIONS
    flags: dict = field(default_factory=dict)
    modules: tuple = ()     # kernel modules that must be there
    layout: int = 1         # one more after a change of `disk` or of assemble()
    notes: tuple = ()       # lines for the manifest
    warning: str = ""       # shown after each build
    update: tuple = ()      # parts of the disk that an update of the whole system has; each also becomes a file beside the image
    boot: tuple = ()        # names of the boot loader files: their lines and the date are not in the manifest inside the system


class Wrong(Exception):
    pass


def check(slug, image):
    """Finds mistakes in a definition."""
    def need(ok, text):
        if not ok:
            raise Wrong("images/%s: %s" % (slug, text))
    need(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug), "the name must be a slug")
    for option in image.options:
        need(option in OPTIONS, "unknown option " + option)
    need(not image.flags or "flags" in image.options, "flags without the option")
    names = [i.name for i in image.inputs]
    need(len(set(names)) == len(names), "two inputs with one name")
    for i in image.inputs:
        need(i.about, i.name + " has no description")
        need(not i.starts or i.kind, i.name + " needs `kind`, for the message")
        need(i.name not in OPTIONS and i.name != PRIVATE, i.name + " is an option")
    for f in image.firmware:
        need(os.path.exists(os.path.join(TOP, "firmware", image.chip, f.name)), "no firmware/%s/%s" % (image.chip, f.name))
        for name in f.inputs:
            need(name in names, "firmware %s: no input %s" % (f.name, name))
    names = [p.name for p in image.disk]
    need(len(set(names)) == len(names), "two parts with one name")
    numbers = sorted(p.number for p in image.disk if p.number)
    need(len(set(numbers)) == len(numbers) and not any(n < 0 for n in numbers), "partition numbers")
    logical = [p for p in image.disk if p.number > 4]
    around = [p for p in image.disk if isinstance(p, Extended)]
    need(len(around) == bool(logical) and all(p.number <= 4 for p in around), "partitions from 5 need one extended partition")
    need([p.number for p in logical] == list(range(5, 5 + len(logical))) and [p.start for p in logical] == sorted(p.start for p in logical),
         "partitions from 5 must follow each other")
    for x in around:
        need(x.tables >= 4096 * len(logical), x.name + " has no room for the tables")
        for p in logical:
            need(x.start + x.tables <= p.start and p.start + p.size <= x.start + x.size, "%s is not inside of %s" % (p.name, x.name))
    need(set(image.update) <= {p.name for p in image.disk if isinstance(p, (Raw, Squash))}, "`update` names a part that is not there")
    parts = sorted(image.disk, key=lambda p: p.start)
    need(parts and parts[0].start >= SECTOR, "the first sector is for the partition table")
    for p in parts:
        need(p.start % SECTOR == 0 and p.size % SECTOR == 0, p.name + " does not start and end at a sector")
    for these in [p for p in parts if p.number < 5], [p for p in parts if p.number > 4]:
        for a, b in zip(these, these[1:]):
            need(a.start + a.size <= b.start, "%s and %s overlap" % (a.name, b.name))
    need(sum(isinstance(p, Squash) for p in parts) <= 1, "only one partition can have the system")


def load(slug, folder=None):
    """The module of an image, with IMAGE and assemble()."""
    folder = folder or os.path.join(TOP, "images")
    path = os.path.join(folder, slug, "image.py")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug) or not os.path.isfile(path):
        raise Wrong("no image %r; known: %s" % (slug, ", ".join(slugs(folder))))
    spec = importlib.util.spec_from_file_location("image_" + slug.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    module.HERE = os.path.dirname(path)
    module.BASE = None
    # A definition can have files with more code beside it.
    sys.path.insert(0, module.HERE)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(module.HERE)
    # Where files such as card/... and parts.lock are looked for
    module.FOLDERS = [module.HERE] + (module.BASE.FOLDERS if module.BASE else [])
    check(slug, module.IMAGE)
    return module


def own(module, name):
    """The path of a file of the definition: in its folder, or in that of the image it is made from"""
    paths = [os.path.join(folder, name) for folder in module.FOLDERS]
    return next((p for p in paths if os.path.exists(p)), paths[0])


def features(module):
    """What the image promises, name -> text: the file `features`. For an image made from another one it has only the differences: more
    features, and lines such as `-name` for those that this image does not have."""
    out = dict(features(module.BASE)) if module.BASE else {}
    path = os.path.join(module.HERE, "features")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f.read().splitlines():
                if line.startswith("-"):
                    if out.pop(line[1:], None) is None:
                        raise Wrong("%s: no feature %s to leave out" % (path, line[1:]))
                elif line and line[0] != "#":
                    name, text = line.split(": ", 1)
                    out[name] = text
    return out


def slugs(folder=None):
    folder = folder or os.path.join(TOP, "images")
    return sorted(d for d in os.listdir(folder) if os.path.isfile(os.path.join(folder, d, "image.py")))
