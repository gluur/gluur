#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""For an image that may never show a USB device to the computer it is plugged into, because the inputs have no `usb-id`.

    images/nanokvm/tests/no_usb.py IMAGE [UBOOT KERNEL WORK]

With UBOOT, KERNEL and WORK, as for trial.py, it also starts the image and looks at what the page gets. QEMU has no USB port of this kind.
Fails if the server gets a number for its USB device, or if anything but the server and the kernel could make such a device. It says
nothing about the boot loader, and not about later: an update to a system with a number, or gluur.conf, can switch USB on.
"""
import base64
import json
import os
import re
import socket
import ssl
import struct
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402

# What makes a USB device: the interface of the kernel, its ready-made devices, the switch of the maker's driver, and our option
MAKERS = rb"usb_gadget|/sys/class/udc|cviusb|\bg_(?:ether|serial|mass_storage|multi|hid|ncm|acm_ms|webcam|printer|zero)\b|--usb-id"
SERVER = "/usr/bin/gluur"
RUN = "/usr/lib/gluur/server-run"  # gives --usb-id to the server, only if there is a number


def fail(text):
    sys.exit("FAIL: " + text)


def live(port, cookie):
    """What the page hears about keyboard and mouse when it has control"""
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with context.wrap_socket(socket.create_connection(("127.0.0.1", port), 30)) as s, s.makefile("rb") as f:
        host = "127.0.0.1:%d" % port
        s.sendall(("GET /api/live HTTP/1.1\r\nHost: %s\r\nOrigin: https://%s\r\nCookie: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: %s\r\n\r\n" % (host, host, cookie, base64.b64encode(os.urandom(16)).decode())).encode())
        answer = f.readline()
        if b" 101 " not in answer:
            fail("/api/live: %r" % answer)
        while f.readline().strip():
            pass
        ask, mask = b'{"type":"control"}', os.urandom(4)
        s.sendall(bytes([0x81, 0x80 | len(ask)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(ask)))
        for _ in range(200):
            kind, size = f.read(2)
            size = struct.unpack(">H", f.read(2))[0] if size == 126 else struct.unpack(">Q", f.read(8))[0] if size == 127 else size
            data = f.read(size)
            if kind & 15 == 1:
                said = json.loads(data)
                if said.get("type") == "control" and said["mine"] and said["ready"]:
                    return said
    fail("/api/live says nothing about keyboard and mouse")


def started(image, program, linux, work):
    import ssh
    import start
    import trial
    os.makedirs(work, exist_ok=True)
    card = trial.Card(linux, image, work, "no-usb", "gluur.limit=900")
    start.without_key(card.disk)
    o = ssh.Owner(program, card.disk, work)
    try:
        o.starts("no USB")
        status, text = o.ask("POST", "/api/setup", {"name": "owner", "password": ssh.FIRST})
        if status >= 300:
            fail("setup: %d %s" % (status, text))
        o.password = ssh.FIRST
        o.log_in("no USB")
        said = live(o.device.web, o.cookie)
        if said["usb"] is not None or said["drive"] is not None:
            fail("the page has keyboard, mouse or drive: %s" % said)
        status, text, _ = o.switch(True)
        if status != 200:
            fail("SSH: %d %s" % (status, text))
        inside = o.ssh("no USB", ssh.FIRST, "ls /sys/kernel/config/usb_gadget 2> /dev/null; ls /dev/hidg* 2> /dev/null; ps -o args | grep -v grep | grep -e --usb-id; logread | grep -o 'start: no keyboard.*'")
        if inside != "start: no keyboard, mouse and drive for the computer, because --usb-id is missing\n":
            fail("in the system: " + inside)
    finally:
        o.device.off()
    os.remove(card.disk)
    print("ok: started: the first visitor becomes administrator, and the page has neither keyboard and mouse nor a drive")


def main():
    if len(sys.argv) not in (2, 5):
        sys.exit(__doc__)
    files = common.system(sys.argv[1])
    numbers = []
    for path, (mode, data) in files.items():
        if not data or path.startswith("/lib/modules/") and "/g_" not in path:
            continue
        # A comment may name one.
        numbers += [(path, n) for n in re.findall(rb"(?m)^[^#\n]*usb[_-]id[= ]+[\"']?([0-9a-fA-F]{4}:[0-9a-fA-F]{4})", data)] if path != SERVER else []
        if path not in (SERVER, RUN) and (re.search(MAKERS, data) or re.search(rb"/g_\w+\.ko$", path.encode())):
            fail("%s can make a USB device" % path)
    if numbers:
        fail("a USB number: %s" % numbers)
    settings = files["/etc/conf.d/gluur"][1]
    if re.findall(rb"(?m)^gluur_usb_id=.*$", settings) != [b"gluur_usb_id="] or not re.search(rb"(?m)^gluur_options=$", settings):
        fail("/etc/conf.d/gluur: a USB number or more options for the server")
    if b'[ -z "$gluur_usb_id" ] || set -- "$@" --usb-id' not in files[RUN][1]:
        fail(RUN + " does not leave out --usb-id without a number")
    print("ok: no USB number, and nothing else that makes a USB device: the computer sees no keyboard, mouse and drive")
    if len(sys.argv) == 5:
        started(*map(os.path.abspath, sys.argv[1:]))


if __name__ == "__main__":
    main()
