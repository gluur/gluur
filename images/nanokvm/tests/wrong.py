# SPDX-License-Identifier: GPL-3.0-only
"""Wrong inputs that only this image can have, for tests/inputs.py, which also gives put, get and remove."""
import copy
import glob
import gzip
import io
import os
import struct
import tarfile
import zlib

import cpio
import fit
from system import System

SRTP = "extra/nk_srtp.ko"


def module(folder, name):
    path, = glob.glob("%s/modules/*/%s" % (folder, name))
    return os.path.relpath(path, folder)


def patch(name, old, new):
    def change(folder):
        path = name if os.path.exists(os.path.join(folder, name)) else module(folder, name)
        data = get(folder, path)  # noqa: F821
        assert len(old) == len(new) and old in data, "nothing to change"
        put(folder, path, data.replace(old, new, 1))  # noqa: F821
    return change


def cut(name, size):
    def change(folder):
        path, = glob.glob(os.path.join(folder, name))
        path = os.path.relpath(path, folder)
        put(folder, path, get(folder, path)[:size])  # noqa: F821
    return change


def other_srtp(folder):
    data = get(folder, module(folder, SRTP))  # noqa: F821
    remove(folder, module(folder, SRTP))  # noqa: F821
    put(folder, "nk_srtp.ko", data.replace(b"vermagic=5.10", b"vermagic=5.11"))  # noqa: F821


def older_archive(folder):
    """With an empty folder /kvmapp, as in archives for another server"""
    path, = glob.glob(os.path.join(folder, "gluur-alpine-*"))
    changed(path, folder="./kvmapp")


def one_system(folder):
    """An archive for a system that writes to itself"""
    path, = glob.glob(os.path.join(folder, "gluur-alpine-*"))
    changed(path, without="./etc/init.d/gluur-state")


def older_settings(folder):
    path, = glob.glob(os.path.join(folder, "gluur-alpine-*"))
    changed(path, line=b"gluur_server=rust\n")


def number_inside(folder):
    path, = glob.glob(os.path.join(folder, "gluur-alpine-*"))
    changed(path, line=b"gluur_usb_id=\n")


def changed(path, folder="", line=b"", without=""):
    """The archive again, with one more folder, one more line in the settings of the server, or without a file"""
    with tarfile.open(path) as old:
        files = old.getmembers()
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as new:
            for m in files:
                if m.name == without:
                    continue
                data = old.extractfile(m).read() if m.isreg() else b""
                if m.name == "./etc/conf.d/gluur":
                    data += line
                    m = copy.copy(m)
                    m.size = len(data)
                new.addfile(m, io.BytesIO(data) if m.isreg() else None)
            if folder:
                m = copy.copy(files[0])
                m.name = folder
                new.addfile(m)
    os.remove(path)  # it is a link to the good one
    with open(path, "wb") as f:
        f.write(out.getvalue())


def ramdisk(*files, plain=False):
    """boot.sd with another ramdisk: (path, content, mode)"""
    def change(folder):
        s = System()
        s.folder("/dev")
        for path, data, mode in files:
            s.add(path, data, mode)
        new = cpio.write(s)
        new = new if plain else gzip.compress(new, 9, mtime=0)
        put(folder, "boot.sd", exchange(get(folder, "boot.sd"), new))  # noqa: F821
    return change


def exchange(blob, new):
    """Puts another ramdisk in a FIT image, with its checksum."""
    tree = fit.nodes(blob)
    node = next(n for n in tree if n.startswith("/images/ramdisk") and "/hash" not in n)
    old, value = tree[node]["data"], tree[node + "/hash-1"]["value"]
    at = blob.index(old) - 12
    assert struct.unpack_from(">II", blob, at) == (3, len(old)) and tree[node + "/hash-1"]["algo"] == b"crc32\0"
    after = at + 12 + (len(old) + 3 & ~3)
    rest = blob[after:].replace(value, struct.pack(">I", zlib.crc32(new)), 1)
    out = bytearray(blob[:at + 4] + struct.pack(">I", len(new)) + blob[at + 8:at + 12] + new.ljust(len(new) + 3 & ~3, b"\0") + rest)
    more = len(out) - len(blob)
    head = list(struct.unpack_from(">10I", out))
    head[1] += more           # size of all
    head[3] += more           # the names come after the nodes
    head[9] += more           # size of the nodes
    struct.pack_into(">10I", out, 0, *head)
    return bytes(out)


CONSOLE = "/dev/console", b"", 0o600


def mounts(device):
    return "/init", b"#!/busybox sh\nmkdir /realroot\nmount -o rw %s /realroot\nexec switch_root /realroot /sbin/init\n" % device, 0o755


RIGHT = [
    ("a ramdisk without /init: the kernel mounts root=", ramdisk(CONSOLE)),
    ("not compressed", ramdisk(CONSOLE, plain=True)),
]
WRONG = [
    ("the ramdisk has an /init", ramdisk(CONSOLE, mounts(b"/dev/mmcblk0p2"))),
    ("the ramdisk has an /init", ramdisk(CONSOLE, ("/init", b"", 0o755))),
    ("the ramdisk has no /dev/console", ramdisk()),
    ("is damaged", cut("gluur-alpine-*", 1000000)),
    ("soph_vi.ko is for kernel 5.11", patch("extra/soph_vi.ko", b"vermagic=5.10", b"vermagic=5.11")),
    ("nk_srtp.ko is for kernel 5.11", other_srtp),
    ("nk_srtp.ko is in modules/ and beside it", lambda d: put(d, "nk_srtp.ko", get(d, module(d, SRTP)))),  # noqa: F821
    ("boot.sd: no configuration", patch("boot.sd", b"config-sg2002_licheervnano_sd", b"config-sg2002_licheervnano_xx")),
    ("boot.sd: wrong checksum", patch("boot.sd", b"PREEMPT", b"preempt")),
    ("boot.sd: cut off", cut("boot.sd", 5000000)),
    ("U-Boot has room for", lambda d: put(d, "boot.sd", get(d, "boot.sd").ljust((16 << 20) + 1, b"\0"))),  # noqa: F821
    ("too old, it has /kvmapp", older_archive),
    ("too old, it has gluur_server=", older_settings),
    ("too old, it has no gluur-state", one_system),
    ("needs one empty gluur_usb_id=", number_inside),
]
