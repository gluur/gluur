#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The clock of a NanoKVM image, in QEMU from U-Boot on, with time servers in its network.

    images/nanokvm/tests/clock.py UBOOT KERNEL IMAGE KEY WORK

As for trial.py. This program is a part of the network: it answers the questions for names and is two time servers, whose time is weeks
after the one of this computer. CUTS=N cuts the power at N moments while the settings are written, 4 without it.
"""
import os
import random
import re
import socket
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import trial  # noqa: E402
from trial import fail  # noqa: E402

WEEKS = 40 * 86400
# QEMU has the addresses 10.0.2.2 and 10.0.2.3 and gives out 10.0.2.15.
SERVERS = {bytes((10, 0, 2, 50)): WEEKS, bytes((10, 0, 2, 51)): WEEKS + 0.4}
NAMES = {"pool.ntp.org": bytes((10, 0, 2, 50)), "time.example.org": bytes((10, 0, 2, 51))}
OWN = b"\x52\x55\x0a\x00\x02\x32"
FILE = "/var/lib/gluur/state/system/time"


def checksum(data):
    total = sum(struct.unpack(">%dH" % (len(data) // 2), data))
    total = (total & 0xFFFF) + (total >> 16)
    return ~(total + (total >> 16)) & 0xFFFF


def ip(source, target, port, to_port, data):
    head = struct.pack(">BBHHHBBH", 0x45, 0, 28 + len(data), 0, 0, 64, 17, 0) + source + target
    return head[:10] + struct.pack(">H", checksum(head)) + head[12:] + struct.pack(">HHHH", port, to_port, 8 + len(data), 0) + data


class Network:
    """Between the device and the network of QEMU: Ethernet frames in UDP packets of this computer"""

    def __init__(self):
        self.device, self.qemu = self.cable(), self.cable()
        self.answers, self.asked = True, []
        threading.Thread(target=self.run, args=(self.device, self.qemu, self.frame), daemon=True).start()
        threading.Thread(target=self.run, args=(self.qemu, self.device, self.with_dns), daemon=True).start()

    @staticmethod
    def cable():
        """Our socket, and the address of the one that QEMU makes"""
        ours = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ours.bind(("127.0.0.1", 0))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            return ours, s.getsockname()

    def options(self):
        def end(name, cable):
            return "socket,id=%s,udp=127.0.0.1:%d,localaddr=127.0.0.1:%d" % (name, cable[0].getsockname()[1], cable[1][1])
        return ["-netdev", end("card", self.device), "-netdev", end("inside", self.qemu),
                "-netdev", "hubport,id=h1,hubid=1,netdev=inside", "-netdev", "hubport,id=h2,hubid=1,netdev=n"]

    @staticmethod
    def run(cable, other, change):
        while True:
            frame = cable[0].recv(65536)
            try:
                frame = change(frame) or frame
            except (struct.error, IndexError):
                pass
            other[0].sendto(frame, other[1])

    @staticmethod
    def with_dns(f):
        """An answer of DHCP names 10.0.2.3 for DNS, too. A network of QEMU with restrict=on leaves that out."""
        if f[12:14] != b"\x08\x00" or f[23] != 17 or f[34:36] != b"\0\x43":
            return None
        at = 42 + 240
        while f[at] != 255:
            at += 1 if f[at] == 0 else 2 + f[at + 1]
        data = f[42:at] + b"\x06\x04\x0a\0\2\3\xff"
        return f[:14] + ip(f[26:30], f[30:34], 67, 68, data)

    def send(self, to, kind, data):
        self.device[0].sendto((to + OWN + kind + data).ljust(60, b"\0"), self.device[1])

    def frame(self, f):
        kind, data = f[12:14], f[14:]
        if kind == b"\x08\x06" and data[6:8] == b"\0\1" and data[24:28] in SERVERS:
            self.send(f[6:12], kind, data[:6] + b"\0\2" + OWN + data[24:28] + data[8:18])
        if kind != b"\x08\x00" or data[9] != 17:
            return
        at = (data[0] & 15) * 4
        mine, theirs = data[16:20], data[12:16]
        port, asked_port = struct.unpack_from(">HH", data, at)
        question = data[at + 8:]
        if asked_port == 53:
            name, end = common.dns_name(question, 12)
            address = NAMES.get(name.lower()) if question[end:end + 2] == b"\0\1" else None
            known = name.lower() in NAMES
            answer = question[:2] + (b"\x81\x80" if known else b"\x81\x83") + b"\0\1" + (b"\0\1" if address else b"\0\0") + b"\0\0\0\0" + question[12:end + 4]
            if address:
                answer += b"\xc0\x0c\0\1\0\1\0\0\0\x05\0\4" + address
        elif asked_port == 123 and mine in SERVERS:
            self.asked.append(mine)
            if not self.answers:
                return
            now = time.time() + SERVERS[mine] + 2208988800
            stamp = struct.pack(">II", int(now) & 0xFFFFFFFF, int(now % 1 * 2 ** 32))
            answer = struct.pack(">BBbbII4s", 0x24, 2, 6, -20, 0, 0, b"TEST") + stamp + question[40:48] + stamp + stamp
        else:
            return
        self.send(f[6:12], kind, ip(mine, theirs, asked_port, port, answer))


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    card = trial.Card(linux, image, work, "clock", "gluur.limit=900")
    version = card.files["/etc/gluur-system-version"][1].decode().strip()
    network = Network()
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    def start(what):
        device = trial.Device(program, card.disk, key, network.options())
        device.starts(what, "a", "kept", version=version)
        return device

    def page():
        return dict(line.split(" ", 1) for line in d.run("cat /run/gluur-time 2> /dev/null || :").splitlines())

    def until(what, limit=90, **want):
        end = time.time() + limit
        while any(page().get(k) != v for k, v in want.items()):
            if time.time() > end:
                fail("%s: %s, not %s\n%s" % (what, page(), want, d.run("cat %s; ps | grep ntpd; logread | grep 'time: '" % FILE, check=False)))
            time.sleep(1)
        return page()

    def difference():
        """How far the clock of the device is from that of this computer"""
        begin = time.time()
        said = int(d.run("date +%s"))
        return said - (begin + time.time()) / 2

    def apply(what, text, mode=600):
        begin = time.time()
        d.run("mkdir -p -m 700 ${f%%/*}; umask 077; printf '%s' > $f.new; chmod %d $f.new; mv $f.new $f; sync; /usr/lib/gluur/system-changed"
              .replace("$f.new", FILE + ".new").replace("$f", FILE).replace("${f%%/*}", os.path.dirname(FILE)) % (text.replace("\n", "\\n"), mode))
        took = time.time() - begin
        if took > 15:
            fail("%s: system-changed took %d s" % (what, took))

    d = start("a new card")
    try:
        got = until("a new card", state="synced", server="10.0.2.50")
        if abs(difference() - WEEKS) > 3 or abs(int(got["checked"]) - time.time() - WEEKS) > 120:
            fail("a new card: %d s from this computer, %s" % (difference(), got))
        said = d.run("logread | grep 'setting time to' || :; ls -l /run/gluur-time; su -s /bin/sh gluur-web -c 'cat /run/gluur-time; echo x > /run/gluur-time' 2>&1 || :")
        if "-rw-r--r-- " not in said or "state synced" not in said or "Permission denied" not in said:
            fail("a new card: who can read and write the file: " + said)
        ok("a new card without a right clock: pool.ntp.org sets it, %d days further; the page can read how it is" % (WEEKS / 86400))

        apply("own server", "ntp on\nserver time.example.org\n")
        got = until("own server", state="synced", server="10.0.2.51")
        if not 0.1 < float(got["offset"]) < 0.7:
            fail("own server: %s" % got)
        ntpd = d.run("pidof ntpd")
        apply("nothing changed", "ntp on\nserver time.example.org\n")
        if d.run("pidof ntpd") != ntpd:
            fail("nothing changed, but ntpd started again")
        ok("an own server by its name, changed while everything runs")

        apply("a bad file", "ntp on\nserver a;reboot\n")
        until("a bad file", state="synced", server="10.0.2.50")
        apply("a file that others can read", "ntp on\nserver time.example.org\n", 644)
        until("a file that others can read", state="synced", server="10.0.2.50")
        if d.run("logread | grep -c 'time: the file with the time servers is not valid'").strip() != "2":
            fail("a bad file: " + d.run("logread | grep 'time: '"))
        ok("a bad file: pool.ntp.org, and a line in the log")

        network.answers = False
        apply("no answer", "ntp on\nserver time.example.org\n")
        until("no answer", state="waiting")
        time.sleep(20)
        if page() != {"state": "waiting"} or network.asked[-1:] != [bytes((10, 0, 2, 51))]:
            fail("no answer: %s" % page())
        d.restart()
        d.starts("a restart without an answer", "a", "kept", version=version)
        until("a restart without an answer", state="waiting")
        if not WEEKS - 300 < difference() < WEEKS + 5:
            fail("after a restart without an answer the clock is %d s from this computer" % difference())
        network.answers = True
        until("the answer comes later", 400, state="synced", server="10.0.2.51")
        ok("no time server answers: everything runs, also after a restart, and the clock goes on from the last time; later it answers")

        apply("off", "ntp off\nserver time.example.org\n")
        until("off", state="off")
        d.restart()
        d.starts("a restart with off", "a", "kept", version=version)
        until("a restart with off", state="off")
        del network.asked[:]
        time.sleep(20)
        if d.run("pidof ntpd || :").strip() or network.asked:
            fail("off, but ntpd runs")
        ok("off: no ntpd and no question to a server, also after a restart")

        cuts, seen = int(os.environ.get("CUTS", 4)), []
        for i in range(cuts):
            d.run("""f=%s; (umask 077; while :; do for s in 'on\\nserver time.example.org' 'off'; do
                printf "ntp $s\\n" > $f.new; sync $f.new 2> /dev/null; mv $f.new $f; sync; done; done) < /dev/null > /dev/null 2>&1 &""" % FILE)
            time.sleep(random.uniform(1, 5))
            d.off()
            d = start("after cut %d" % (i + 1))
            text = d.run("cat " + FILE)
            if text not in ("ntp off\n", "ntp on\nserver time.example.org\n"):
                fail("after a cut the file has %r" % text)
            got = until("after a cut", state="off" if "off" in text else "synced")
            seen.append(got["state"])
        ok("the power is cut %d times while the file is written: it is always complete, and counts at the start (%s)" % (cuts, ", ".join(seen)))
        log = d.run("logread | grep -c 'gluur.*time: '; cat /run/openrc/rc.log 2> /dev/null | grep -i error || :")
        if re.search("(?i)error", log):
            fail(log)
    finally:
        d.off()


if __name__ == "__main__":
    main()
