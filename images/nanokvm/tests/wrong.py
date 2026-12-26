# SPDX-License-Identifier: GPL-3.0-only
"""Wrong inputs that only this image can have, for tests/inputs.py, which also gives put, get and remove. INPUTS has the Rust server."""
import glob
import os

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


def go_server(folder):
    put(folder, "server/NanoKVM-Server", get(folder, "server/gluur"))  # noqa: F821
    remove(folder, "server/gluur")  # noqa: F821


def go_with(name, data):
    def change(folder):
        go_server(folder)
        if os.path.exists(folder + "/usb-id"):
            remove(folder, "usb-id")  # noqa: F821
        if name:
            put(folder, name, data)  # noqa: F821
    return change


WRONG = [
    ("is damaged", cut("gluur-alpine-*", 1000000)),
    ("soph_vi.ko is for kernel 5.11", patch("extra/soph_vi.ko", b"vermagic=5.10", b"vermagic=5.11")),
    ("nk_srtp.ko is for kernel 5.11", other_srtp),
    ("nk_srtp.ko is in modules/ and beside it", lambda d: put(d, "nk_srtp.ko", get(d, module(d, SRTP)))),  # noqa: F821
    ("boot.sd: no configuration", patch("boot.sd", b"config-sg2002_licheervnano_sd", b"config-sg2002_licheervnano_xx")),
    ("boot.sd: wrong checksum", patch("boot.sd", b"PREEMPT", b"preempt")),
    ("boot.sd: cut off", cut("boot.sd", 5000000)),
    ("U-Boot has room for", lambda d: put(d, "boot.sd", get(d, "boot.sd") + bytes(5000000))),  # noqa: F821
    ("server/gluur and server/NanoKVM-Server: keep one", lambda d: put(d, "server/NanoKVM-Server", get(d, "server/gluur"))),  # noqa: F821
    ("missing in the inputs: server/gluur", lambda d: remove(d, "server/gluur")),  # noqa: F821
    ("missing in the inputs: server/web/index.html", go_with("", b"")),
    ("usb-id is only for the Rust server", go_with("usb-id", b"1234:abcd")),
]
