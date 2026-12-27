# SPDX-License-Identifier: GPL-3.0-only
"""Wrong inputs that only this image can have, for tests/inputs.py, which also gives put, get and remove."""
import copy
import glob
import io
import os
import tarfile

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


def older_settings(folder):
    path, = glob.glob(os.path.join(folder, "gluur-alpine-*"))
    changed(path, line=b"gluur_server=rust\n")


def number_inside(folder):
    path, = glob.glob(os.path.join(folder, "gluur-alpine-*"))
    changed(path, line=b"gluur_usb_id=\n")


def changed(path, folder="", line=b""):
    """The archive again, with one more folder, or one more line in the settings of the server"""
    with tarfile.open(path) as old:
        files = old.getmembers()
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as new:
            for m in files:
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


WRONG = [
    ("is damaged", cut("gluur-alpine-*", 1000000)),
    ("soph_vi.ko is for kernel 5.11", patch("extra/soph_vi.ko", b"vermagic=5.10", b"vermagic=5.11")),
    ("nk_srtp.ko is for kernel 5.11", other_srtp),
    ("nk_srtp.ko is in modules/ and beside it", lambda d: put(d, "nk_srtp.ko", get(d, module(d, SRTP)))),  # noqa: F821
    ("boot.sd: no configuration", patch("boot.sd", b"config-sg2002_licheervnano_sd", b"config-sg2002_licheervnano_xx")),
    ("boot.sd: wrong checksum", patch("boot.sd", b"PREEMPT", b"preempt")),
    ("boot.sd: cut off", cut("boot.sd", 5000000)),
    ("U-Boot has room for", lambda d: put(d, "boot.sd", get(d, "boot.sd") + bytes(5000000))),  # noqa: F821
    ("too old, it has /kvmapp", older_archive),
    ("too old, it has gluur_server=", older_settings),
    ("needs one empty gluur_usb_id=", number_inside),
]
