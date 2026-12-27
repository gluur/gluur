# SPDX-License-Identifier: BSD-3-Clause
"""Checks that every image needs. They end the build with a reason."""
import base64
import hashlib
import re
import stat
import struct
import sys

# Name -> 32 or 64 bits (as ELF has it) and the ELF number of the processor
PROCESSORS = {"riscv64": (2, 243), "arm64": (2, 183), "armv7": (1, 40)}


def fail(text):
    sys.exit("build-image: " + text)


def is_for(data, processor):
    bits, number = PROCESSORS[processor]
    return data[:4] == b"\x7fELF" and data[4] == bits and struct.unpack_from("<H", data, 18)[0] == number


def program(name, data, processor, static=False):
    if not is_for(data, processor):
        fail("%s is not a program for %s" % (name, processor))
    if static:
        at, size, count = (struct.unpack_from("<Q", data, 32) + struct.unpack_from("<HH", data, 54) if data[4] == 2 else
                           struct.unpack_from("<I", data, 28) + struct.unpack_from("<HH", data, 42))
        if any(struct.unpack_from("<I", data, at + n * size)[0] == 3 for n in range(count)):
            fail(name + " is not linked statically")


def module(name, data, processor, release):
    """A kernel module for this processor and kernel"""
    if not is_for(data, processor):
        fail("not a %s module: %s" % (processor, name))
    found = re.search(rb"vermagic=(\S+)", data)
    if not found:
        fail("no kernel release in " + name)
    if found.group(1).decode() != release:
        fail("%s is for kernel %s, not %s" % (name, found.group(1).decode(), release))


def usb_number(text, private, version):
    """pid.codes keeps 1209:0001 to 1209:0010 for private tests. Nobody may give them to others.

    1d6b:0104 is the shared number of the Linux Foundation for a device with several functions. Only test versions may use it.
    """
    if not re.fullmatch(r"(?!0000)[0-9a-f]{4}:[0-9a-f]{4}", text):
        fail("usb-id must be like 1234:abcd")
    vendor, product = (int(v, 16) for v in text.split(":"))
    if vendor == 0x1209 and 1 <= product <= 0x10 and not private:
        fail("%s is a USB number for private tests and may not be in a released image" % text)
    if vendor == 0x1d6b and "-" not in version.split("+")[0]:
        fail("%s is a shared USB number, only for versions such as 1.0.0-rc.1, and not for %s" % (text, version))


def public_keys(data):
    """Checks the lines and returns a short description of each."""
    if b"PRIVATE KEY" in data:
        fail("authorized_keys holds a PRIVATE key. Take it out, and do not use that key again if others saw the file.")
    out = []
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        found = re.search(r"(?:^|\s)((?:sk-)?(?:ssh|ecdsa)-\S+) ([A-Za-z0-9+/=]+)(?: (.*))?$", line)
        if not found:
            fail("authorized_keys: not a public key: %.40s" % line)
        digest = base64.b64encode(hashlib.sha256(base64.b64decode(found.group(2))).digest()).decode().rstrip("=")
        out.append("%s SHA256:%s %s" % (found.group(1), digest, found.group(3) or ""))
    if not out:
        fail("authorized_keys has no key; leave the file out instead")
    return out


def no_secrets(system):
    """Nothing secret in the system, and nothing that has to be different on each device"""
    for path, (mode, content) in system.items():
        if re.search(r"/etc/ssh/ssh_host_|/root/\.ssh|/etc/kvm/.|/authorized_keys$|^/device_key$|"
                     r"/etc/(wpa_supplicant|hostapd)\.conf$", path):
            fail("must not be in an image: " + path)
        if stat.S_ISREG(mode) and b"-----BEGIN" in content and re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\n[A-Za-z0-9+/]{40}", content):
            fail("private key in " + path)
    # /etc/shadow can be a link to a file that the start makes from the second one.
    places = [p for p in ("/etc/shadow", "/usr/share/gluur/shadow") if stat.S_ISREG(system.get(p, (0, b""))[0])]
    if "/etc/shadow" in system and not places:
        fail("/etc/shadow is a link, and /usr/share/gluur/shadow is not there")
    for place in places:
        if any(not re.match(r"[^:]+:[*!]:", line) for line in system[place][1].decode().splitlines()):
            fail("an account can log in with a password: " + place)
