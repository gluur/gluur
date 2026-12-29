#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The name of a device with a NanoKVM image, in QEMU from U-Boot on: chosen in the web page while the network is on, and what remains of it.

    images/nanokvm/tests/hostname.py UBOOT KERNEL IMAGE KEY WORK

As for clock.py, whose network it uses. This program also is another device there, which has some of the names already, and in the end a
second real one has the same name.
CUTS=N cuts the power at N moments while the name is written, 4 without it.
"""
import json
import os
import random
import re
import ssl
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import clock  # noqa: E402
import common  # noqa: E402
import fat16  # noqa: E402
import start as page_of  # noqa: E402
import trial  # noqa: E402
from trial import fail  # noqa: E402

FILE = "/var/lib/gluur/state/system/hostname"
RIVAL, GROUP = bytes((10, 0, 2, 60)), bytes((224, 0, 0, 251))
OTHER = b"\x52\x55\x0a\x00\x02\x10"
OWN = "gluur"  # the image does not know the number of a chip here


class Network(clock.Network):
    """Hears the names that the device announces and gives to the router, and has the names in `taken` itself."""

    def __init__(self):
        self.taken, self.announced, self.asked_with, self.addresses = set(), [], [], set()
        self.other = None
        super().__init__()

    def meet(self, other):
        """What one device says with mDNS reaches the other. Both have the same addresses, so the packets change on the way."""
        self.other, other.other = other, self

    def pass_on(self, f):
        data = f[14 + (f[14] & 15) * 4 + 8:]
        data = data.replace(bytes((10, 0, 2, 15)), bytes((10, 0, 2, 16))).replace(b"\x0215\x012\x010\x0210\x07in-addr", b"\x0216\x012\x010\x0210\x07in-addr")
        # The IPv6 address too, and its name for the way back, which begins with the last digit
        data = data.replace(b"\x54\0\xff\xfe\x12\x34\x56", b"\x54\0\xff\xfe\x12\x34\x57").replace(b"\x016\x015\x014\x013\x012\x011", b"\x017\x015\x014\x013\x012\x011")
        to = b"\x01\0\x5e\0\0\xfb"
        self.other.device[0].sendto(to + OTHER + b"\x08\0" + clock.ip(bytes((10, 0, 2, 16)), GROUP, 5353, 5353, data), self.other.device[1])

    def frame(self, f):
        self.addresses.add(f[6:12])
        names, asked = common.heard(bytes(24) + struct.pack("<4I", 0, 0, len(f), len(f)) + f)
        self.announced.extend(names)
        self.asked_with.extend(asked)
        if f[12:14] == b"\x08\0" and f[23] == 17:
            at = 14 + (f[14] & 15) * 4
            data = f[at + 8:]
            if f[at + 2:at + 4] == b"\x14\xe9" and self.other:
                self.pass_on(f)
            if f[at + 2:at + 4] == b"\x14\xe9" and not data[2] & 0x80:
                place = 12
                for _ in range(struct.unpack_from(">H", data, 4)[0]):
                    name, end = common.dns_name(data, place)
                    label = name.removesuffix(".local")
                    if name.endswith(".local") and label in self.taken:
                        answer = bytes([len(label)]) + label.encode() + b"\5local\0" + b"\0\1\x80\1\0\0\0\x78\0\4" + RIVAL
                        packet = clock.ip(RIVAL, GROUP, 5353, 5353, b"\0\0\x84\0\0\0\0\1\0\0\0\0" + answer)
                        self.send(b"\x01\0\x5e\0\0\xfb", b"\x08\0", packet)
                    place = end + 4
        return super().frame(f)


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    card = trial.Card(linux, image, work, "hostname", "gluur.limit=900")
    version = card.files["/etc/gluur-system-version"][1].decode().strip()
    network = Network()
    last = time.time()
    cookie, address, other = "", None, None

    def swap():
        """The other one of two devices"""
        nonlocal d, network, cookie, address, other
        (d, network, cookie, address), other = other, (d, network, cookie, address)

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    def start(what, disk=card.disk):
        device = trial.Device(program, disk, key, network.options())
        device.starts(what, "a", "kept", version=version)
        return device

    def ask(method, path, body=None, want=200):
        nonlocal cookie
        status, text, new = page_of.ask(d.web, method, path, body, cookie)
        cookie = new or cookie
        if status != want:
            fail("%s %s: %d %s" % (method, path, status, text))
        return json.loads(text) if text.startswith("{") else None

    def log_in():
        nonlocal cookie
        cookie = ""
        ask("POST", "/api/login", {"name": "owner", "password": page_of.SECRET})

    def certificate():
        """The names in it"""
        pem = ssl.get_server_certificate(("127.0.0.1", d.web))
        said = subprocess.run(["openssl", "x509", "-noout", "-ext", "subjectAltName"], input=pem, text=True, stdout=subprocess.PIPE, check=True).stdout
        return set(re.findall(r"DNS:([^,\s]+)", said))

    def is_called(what, chosen, announced=None, limit=60):
        """Everything that has the name"""
        nonlocal address
        name = chosen or OWN
        announced = announced or name
        end = time.time() + limit
        script = """hostname; cat /run/gluur-hostname 2> /dev/null || echo none; cat /run/gluur-hostname-default; cat /run/gluur-name 2> /dev/null || echo nothing;
            cat /sys/class/net/eth0/address; grep -c "127.0.1.1.%s$" /etc/hosts; cat /var/lib/gluur/hostname; pidof avahi-daemon | wc -w""" % name
        while True:
            got = d.run(script).splitlines()
            address = address or got[4]
            want = [name, chosen or "none", "default " + OWN, announced + ".local", address, "1", name, got[7]]
            if got == want:
                break
            if time.time() > end:
                fail("%s: %s, not %s\n%s" % (what, got, want, d.run("logread | grep -E 'avahi|hostname' | tail -n 20")))
            time.sleep(1)
        if network.announced[-1:] != [announced]:
            fail("%s: heard in the network: %s" % (what, network.announced[-5:]))
        end = time.time() + 40
        while announced.lower() + ".local" not in certificate():
            if time.time() > end:
                fail("%s: the certificate has %s" % (what, certificate()))
            time.sleep(2)

    def rename(what, name, announced=None):
        """In the page. The answer has the name that the device got, and the connection stays."""
        begin = time.time()
        got = ask("POST", "/api/hostname", {"name": name, "password": page_of.SECRET})
        took = time.time() - begin
        used = (announced or name or OWN) + ".local"
        if (got["name"], got["default"], got["used"], got["settled"]) != (name, OWN, used, True) or took > 20:
            fail("%s: %d s, %s" % (what, took, got))
        said = d.run("stat -c '%%u %%a' %s; cat %s" % (FILE, FILE), check=False) or ""
        if said != ("0 644\n%s\n" % name if name else ""):
            fail("%s: the file: %r" % (what, said))
        is_called(what, name, announced)
        return took

    def apply(what, script):
        d.run("f=%s; umask 022; %s; sync; /usr/lib/gluur/system-changed" % (FILE, script))

    d = start("a new card")
    try:
        ask("POST", "/api/setup", {"name": "owner", "password": page_of.SECRET})
        time.sleep(10)  # sshd starts again, because root gets the password
        is_called("a new card", "")
        if not ask("GET", "/api/hostname")["possible"]:
            fail("the page does not offer the name")
        boot = d.run("cat /proc/sys/kernel/random/boot_id; pidof udhcpc; cat /run/gluur-server")
        times = [rename("the first name", "kvm-1"), rename("the second name", "Desk-beef")]
        if set(network.asked_with) != {OWN}:
            fail("DHCP: %s" % network.asked_with)
        times.append(rename("empty again", ""))
        if d.run("cat /proc/sys/kernel/random/boot_id; pidof udhcpc; cat /run/gluur-server") != boot:
            fail("something was restarted for a name")
        ok("two names in the page and none again, with the network on: in use everywhere after %s s, in the network and the certificate, too; eth0 keeps its address" %
           ", ".join("%d" % t for t in times))

        avahi = d.run("pidof avahi-daemon")
        apply("nothing changed", ":")
        ask("POST", "/api/hostname", {"name": "a b", "password": page_of.SECRET}, 422)
        if d.run("pidof avahi-daemon") != avahi:
            fail("nothing changed, but the announcement started again")
        network.taken = {"den", "den-2"}
        rename("another device has it", "den", "den-3")
        ok("another device has the name: den-3.local is announced, shown and in the certificate; no change starts nothing again")

        # avahi counts on from a number that the name has already.
        for name, instead in ("kvm-1", "kvm-2"), ("kvm-9", "kvm-10"), ("kvm-01", "kvm-01-2"):
            network.taken = {name}
            rename("another device has a name with a number", name, instead)
            print("    another device is %s: %s" % (name, json.dumps(ask("GET", "/api/hostname"))), flush=True)
        network.taken = set()
        ok("another device has a name that ends with a number: the next one is announced, shown and in the certificate")

        d.run("printf '#!/bin/sh\\nexit 1\\n' > /run/no; chmod 755 /run/no; pkill -x avahi-daemon; mount --bind /run/no /usr/sbin/avahi-daemon")
        got = ask("POST", "/api/hostname", {"name": "silent", "password": page_of.SECRET})
        if got["used"] or got["settled"] or got["name"] != "silent":
            fail("nothing is announced, but the page gets %s" % got)
        print("    nothing is announced: %s" % json.dumps(got), flush=True)
        d.run("umount /usr/sbin/avahi-daemon; /usr/lib/gluur/system-changed")
        is_called("announced again", "silent")
        ok("the system announces nothing: the page gets no address to show; later the name comes")

        rename("before the bad ones", "good")
        for script in "echo 'a b' > $f", "echo -x > $f", "head -c 300 /dev/zero | tr '\\0' a > $f", "head -c 50 /dev/urandom > $f", "rm $f; ln -s /etc/passwd $f", "rm $f; mkdir $f":
            apply("a bad file", script)
            is_called("a bad file: " + script, "")
        d.run("rmdir " + FILE)
        apply("a good file", "echo good > $f")
        is_called("a good file", "good")
        ok("a damaged file, a link and a folder: the device has its own name, and a good file counts again")

        del network.asked_with[:]
        d.restart()
        d.starts("a restart", "a", "kept", version=version)
        is_called("a restart", "good")
        if set(network.asked_with) != {"good"}:
            fail("DHCP after a restart: %s" % network.asked_with)
        log_in()
        rename("a name of the owner like one from the chip", "gluur-beef")
        d.run("sync")
        d.off()
        d = start("the plug")
        is_called("the plug", "gluur-beef")
        apply("a bad file before a restart", "echo 'a b' > $f")
        d.restart()
        d.starts("a restart with a bad file", "a", "kept", version=version)
        is_called("a restart with a bad file", "")
        ok("after a restart and after pulling the plug the name is the same, and the router gets it; a bad file does no harm")

        cuts, seen = int(os.environ.get("CUTS", 4)), []
        for i in range(cuts):
            d.run("""f=%s; (while :; do for s in cut-one cut-two ''; do
                if [ -n "$s" ]; then echo $s > $f.new; sync $f.new 2> /dev/null; mv $f.new $f; else rm $f; fi; sync; /usr/lib/gluur/system-changed; done; done) < /dev/null > /dev/null 2>&1 &""" % FILE)
            time.sleep(random.uniform(1, 8))
            d.off()
            d = start("after cut %d" % (i + 1))
            text = (d.run("cat " + FILE, check=False) or "").strip()
            if text not in ("", "cut-one", "cut-two"):
                fail("after a cut the file has %r" % text)
            is_called("after a cut", text)
            seen.append(text or "none")
        ok("the power is cut %d times while names are written: each start has the name in the file (%s)" % (cuts, ", ".join(seen)))

        d.run("sync")
        d.off()
        size = common.MARK - common.SETTINGS
        files = fat16.read(card.bytes(common.SETTINGS, size))
        files = {**{n: v for n, v in files.items() if n.lower() != "result.txt"}, "gluur.toml": b"[device]\nhostname = \"from-card\"\n"}
        card.place(common.SETTINGS, fat16.make(size // 512, "GLUUR", list(files.items()))[0])
        d = start("a name on the card")
        is_called("a name on the card", "from-card")
        log_in()
        rename("the page after the card", "last-one")
        ok("gluur.toml on the card gives a name, and the page changes it")
        if len(network.addresses) != 1:
            fail("addresses of Ethernet: %s" % [a.hex() for a in network.addresses])

        # The system cannot take the name. "identity" comes from a file that is only there until the next start.
        d.run("printf '#!/bin/sh\\necho no name >&2\\nexit 1\\n' > /run/no; chmod 755 /run/no; mount --bind /run/no /usr/lib/gluur/identity")
        begin = time.time()
        got = ask("POST", "/api/hostname", {"name": "never", "password": page_of.SECRET})
        said = d.run("hostname; cat /run/gluur-name; logread | grep -c 'no name' || :").split()
        if got["settled"] or got["used"] != "last-one.local" or said[:2] != ["last-one", "last-one.local"] or said[2] == "0":
            fail("a name that cannot be set: the page says %s, the system %s" % (got, said))
        if "never" in network.announced:
            fail("a name that cannot be set is announced")
        print("    the page answers after %d s: %s" % (time.time() - begin, json.dumps(got)), flush=True)
        d.restart()
        d.starts("a name that could not be set, after a restart", "a", "kept", version=version)
        is_called("a name that could not be set, after a restart", "never")
        ok("a name that the system cannot set: the page says that %s is in use; the next start takes the new one" % got["used"])

        log_in()
        rename("before the second device", "room")
        first, network = network, Network()
        other = d, first, cookie, address
        cookie, address = "", None
        disks = trial.Card(linux, image, work, "second", "gluur.limit=900")
        d = start("the second device", disks.disk)
        network.meet(first)
        ask("POST", "/api/setup", {"name": "owner", "password": page_of.SECRET})
        time.sleep(10)  # sshd starts again, because root gets the password
        took = rename("the same name in the second device", "room", "room-2")
        swap()
        is_called("the first device", "room")
        swap()
        rename("the second device, empty", "")
        rename("the second device again", "room", "room-2")
        swap()
        rename("the first device goes away", "room-a")
        swap()
        is_called("the second device keeps its name until it starts again", "room", "room-2")
        d.restart()
        d.starts("the second device, after a restart", "a", "kept", version=version)
        is_called("the second device, after a restart", "room")
        ok("two devices get the same name: the second is room-2.local after %d s, also in its certificate, and room.local after the first one has another name and it started again" % took)
    finally:
        d.off()
        if other:
            other[0].off()


if __name__ == "__main__":
    main()
