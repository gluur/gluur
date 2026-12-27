# SPDX-License-Identifier: BSD-3-Clause
"""What the computer sees at the USB port, if the device is its own computer: with a kernel that has USB_DUMMY_HCD, see eject.py."""
import base64
import json
import os
import socket
import ssl
import struct
import time

from trial import fail

INPUTS = 3  # the keyboard and two mice
KEY, RELATIVE, ABSOLUTE = 1, 2, 3
# For the shell on the device: the folder of the one USB device with this number
FIND = """d=; for f in /sys/bus/usb/devices/*/idVendor; do f=${f%%/idVendor}
[ "$(cat $f/idVendor):$(cat $f/idProduct)" != %s ] || d=$d$(readlink -f $f); done; [ -d "$d" ] || exit 1; """
OURS = 'for e in /sys/class/input/event*; do case $(readlink -f $e) in "$d"/*) echo ${e##*/} ;; esac; done'


class Page:
    """The live connection of an open page"""

    def __init__(self, port, cookie):
        tls = ssl.create_default_context()
        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
        self.s = tls.wrap_socket(socket.create_connection(("127.0.0.1", port), 30))
        host = "127.0.0.1:%d" % port
        self.s.sendall(("GET /api/live HTTP/1.1\r\nHost: %s\r\nOrigin: https://%s\r\nCookie: %s\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                        "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: %s\r\n\r\n" % (host, host, cookie, base64.b64encode(os.urandom(16)).decode())).encode())
        self.data = b""
        while b"\r\n\r\n" not in self.data:
            self._more()
        head, self.data = self.data.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            fail("no live connection: " + head.decode(errors="replace"))

    def _more(self):
        got = self.s.recv(65536)
        if not got:
            fail("the server ended the live connection")
        self.data += got

    def _take(self, count):
        while len(self.data) < count:
            self._more()
        out, self.data = self.data[:count], self.data[count:]
        return out

    def send(self, kind, data):
        """kind: 1 text, 2 binary, 10 the answer to a ping"""
        mask = os.urandom(4)
        size = bytes([0x80 | len(data)]) if len(data) < 126 else b"\xfe" + struct.pack(">H", len(data))
        self.s.sendall(bytes([0x80 | kind]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def ask(self, **message):
        self.send(1, json.dumps(message).encode())

    def until(self, what, good, seconds=60):
        """Waits until the server says this about keyboard, mouse and drive."""
        end, last = time.time() + seconds, None
        while time.time() < end:
            self.s.settimeout(max(1, end - time.time()))
            try:
                first, size = self._take(2)
                if size > 125:
                    size = int.from_bytes(self._take(2 if size == 126 else 8), "big")
                data = self._take(size)
            except TimeoutError:
                break
            if first & 15 == 9:
                self.send(10, data)
            elif first & 15 == 1:
                message = json.loads(data)
                if message.get("type") == "control":
                    last = message
                    self.ask(type="heard", role=message["role"])  # as our page does: keys after this are for this input role
                    if good(message):
                        return
        fail("%s: the server says %s" % (what, last))


def check(what, o, password, number):
    """o: the Owner of ssh.py, logged in to the page. The computer sees this number, and the keyboard, both mice and the drive work."""
    def run(command, end=None):
        """On the device, also until the answer is this one"""
        for _ in range(40):
            said = o.ssh(what, password, "(%s) 2>&1 || :" % command).strip()
            if end is None or said == end:
                return said
            time.sleep(1)
        return fail("%s: %s\nsays %s, and not %s" % (what, command, said, end))

    find = FIND % number
    run(find + "cat $d/manufacturer $d/product; ls /sys/kernel/config/usb_gadget | wc -l", "Gluur\nGluur KVM\n1")
    run("ls -d /sys/bus/usb/devices/*-[0-9] | wc -l", "1")
    run(find + OURS + " | wc -l", str(INPUTS))
    names = run(find + OURS).split()
    run("rm -rf /run/heard; mkdir /run/heard; cd /run/heard; for e in %s; do (exec cat /dev/input/$e > $e 2> /dev/null < /dev/null) & done; sleep 1; ls | wc -l" % " ".join(names), str(INPUTS))
    page = Page(o.device.web, o.cookie)
    page.until(what, lambda m: m.get("mine") and m.get("ready") and m.get("usb") == "ready" and m.get("drive"))
    time.sleep(2)
    for data in ((1, 0, 4, 0, 0, 0, 0, 0), (1, 0, 0, 0, 0, 0, 0, 0), (2, 0, 0, 0x10, 0, 0x20, 0), (2, 1, 0, 0x10, 0, 0x20, 0), (5, 0, 5, 0xfb, 1)):
        page.send(2, bytes(data))
        time.sleep(0.2)
    time.sleep(3)
    want = {"the letter": {(KEY, 30, 1), (KEY, 30, 0)}, "the place": {(ABSOLUTE, 0, 0x1000), (ABSOLUTE, 1, 0x2000), (KEY, 272, 1)},
            "the movement": {(RELATIVE, 0, 5), (RELATIVE, 1, -5), (RELATIVE, 8, 1)}}
    heard = {}
    for name in names:
        data = base64.b64decode(run("base64 /run/heard/" + name))
        heard[name] = {struct.unpack("<HHi", data[at + 16:at + 24]) for at in range(0, len(data), 24)}
    for part, events in want.items():
        if sum(events <= got for got in heard.values()) != 1:
            fail("%s: %s did not arrive at one of %s" % (what, part, heard))
    run("pkill -x -f 'cat /dev/input/event[0-9]*'")

    run("mkdir -p /data/images; chmod 755 /data/images; f=/data/images/usb.iso; yes number | head -c 4096000 > $f; chmod 644 $f")
    for cd, disk in (True, "sr"), (False, "sd"):
        page.ask(type="insert", name="usb.iso", cd=cd)
        page.until(what + ", insert", lambda m: m["drive"]["inserted"] == "usb.iso" and m["drive"]["cd"] is cd and not m["drive"]["problem"])
        run(find + 'for b in /sys/block/%s*; do case $(readlink -f $b) in "$d"/*) head -c 6 /dev/${b##*/} ;; esac; done' % disk, "number")
        time.sleep(1)
        page.ask(type="eject")
        page.until(what + ", eject", lambda m: not m["drive"]["inserted"] and not m["drive"]["problem"])
    page.s.close()
