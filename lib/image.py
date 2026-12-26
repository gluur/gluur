# SPDX-License-Identifier: GPL-3.0-only
"""Puts the inputs together into an SD card image. See build-image.sh."""
import base64
import glob
import hashlib
import os
import re
import stat
import struct
import subprocess
import sys
import tarfile
import uuid
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ext4  # noqa: E402
import fat16  # noqa: E402
import fit  # noqa: E402

SECTOR = 512
P1_START = 1  # as on the stock card
P3_START = 65536  # 32 MB. Between the two others, so that the image stays small
P3_SIZE = 16 << 20
P2_START = P3_START + P3_SIZE // SECTOR
P2_END = 2080 << 20  # it never changes on the card; the data partition follows
P2_FILLED = 256 << 20  # the file system in the image; the first start grows it
FIP_MAX = 1 << 20
HERE = os.path.dirname(os.path.abspath(__file__))
CARD = os.path.join(HERE, "..", "card")
FIRMWARE = os.path.join(HERE, "..", "firmware", "sg2002")
FLAGS = {
    "no-hw-pins": "leaves GPIO 503, 505 and 451 alone",
    "no-wifi": "loads no Wi-Fi driver",
    "usb.disk0": "an empty USB drive from the start, for the images of the Go server",
    "usb.rndis0": "USB network (RNDIS)",
    "usb.ncm": "USB network (NCM)",
    "disable_hid": "no USB keyboard and mouse",
    "usb.notwakeup": "USB does not wake the host",
    "BIOS": "USB keyboard in boot mode",
}


def fail(text):
    sys.exit("build-image: " + text)


def read(path):
    with open(path, "rb") as f:
        return f.read()


class Inputs:
    """Reads files and notes the checksum of each."""

    def __init__(self, folder):
        self.folder = folder
        self.sums = {}

    def has(self, name):
        return os.path.exists(os.path.join(self.folder, name))

    def file(self, name, required=True):
        path = os.path.join(self.folder, name)
        if not os.path.isfile(path):
            if required:
                fail("missing in the inputs: " + name)
            return None
        data = read(path)
        if not data:
            fail("empty: " + name)
        self.sums[name] = hashlib.sha256(data).hexdigest()
        return data

    def tree(self, name):
        """Path below the folder -> content."""
        out = {}
        top = os.path.join(self.folder, name)
        for folder, dirs, files in os.walk(top, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(folder, d)))
            for f in sorted(files):
                path = os.path.join(folder, f)
                rel = os.path.relpath(path, top)
                if f in (".DS_Store",) or f.startswith("._"):
                    continue
                if os.path.islink(path) and not os.path.isfile(path):
                    fail("link to nowhere: " + path)
                out[rel] = read(path)
                self.sums[name + "/" + rel] = hashlib.sha256(out[rel]).hexdigest()
        return out


def is_riscv(data):
    return data[:5] == b"\x7fELF\x02" and struct.unpack_from("<H", data, 18)[0] == 243


def module_release(name, data):
    if not is_riscv(data):
        fail("not a riscv64 module: " + name)
    found = re.search(rb"vermagic=(\S+)", data)
    if not found:
        fail("no kernel release in " + name)
    return found.group(1).decode()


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
        blob = base64.b64decode(found.group(2))
        digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
        out.append("%s SHA256:%s %s" % (found.group(1), digest, found.group(3) or ""))
    if not out:
        fail("authorized_keys has no key; leave the file out instead")
    return out


def root_entries(data):
    """Path -> (mode, content) from the archive of the Alpine system."""
    import io
    out, newest = {}, 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar:
            path = os.path.normpath("/" + m.name)
            newest = max(newest, int(m.mtime))
            if path == "/":
                continue
            if m.uid or m.gid:
                fail("not owned by root in the archive: " + path)
            if m.isdir():
                out[path] = stat.S_IFDIR | m.mode, b""
            elif m.issym():
                out[path] = stat.S_IFLNK | 0o777, m.linkname.encode()
            elif m.islnk():
                out[path] = out[os.path.normpath("/" + m.linkname)]
            elif m.isreg():
                out[path] = stat.S_IFREG | m.mode, tar.extractfile(m).read()
            else:
                fail("unexpected kind of file in the archive: " + path)
    return out, newest


def is_test_number(usb_id):
    """pid.codes keeps 1209:0001 to 1209:0010 for private tests. Nobody may give them to others."""
    vendor, product = (int(v, 16) for v in usb_id.split(":"))
    return vendor == 0x1209 and 1 <= product <= 0x10


def use_rust_server(root, add, program, usb_id):
    """The program gluur in place of the Go server. It defines the USB device and manages the network."""
    add("/usr/bin/gluur", program, 0o755)
    path = "/etc/conf.d/gluur"
    settings = root[path][1].decode()
    for old, new in (("gluur_server=go", "gluur_server=rust"), ("usb_by_server=no", "usb_by_server=yes"),
                     ("gluur_usb_id=", "gluur_usb_id=" + usb_id)):
        if settings.count("\n%s\n" % old) != 1:
            fail("the archive is too old for the Rust server: no %s in %s" % (old, path))
        settings = settings.replace("\n%s\n" % old, "\n%s\n" % new)
    root[path] = root[path][0], settings.encode()
    link = stat.S_IFLNK | 0o777
    root["/etc/resolv.conf"] = link, b"/run/gluur-net/resolv.conf"


def chs(sector):
    head, rest = sector // 63 % 255, sector % 63
    cylinder = min(sector // (63 * 255), 1023)
    return bytes((head, rest + 1 | cylinder >> 2 & 0xc0, cylinder & 0xff))


def partition(active, kind, start, count):
    return struct.pack("<B3sB3sII", 0x80 if active else 0, chs(start), kind, chs(start + count - 1), start, count)


def image_name(device):
    """gluur-DEVICE-VERSION.img, with the version from the Git tag of this repository"""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", device):
        fail("DEVICE must be the slug of a device or family, such as sg2002")
    try:
        tag = subprocess.run(["git", "-C", HERE, "describe", "--tags", "--match", "v[0-9]*", "--dirty"],
                             check=True, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        fail("no version: this repository has no Git tag such as v0.1.0")
    # As in the server: commits after the tag come behind a +. With a - they would make 0.1.0 older than itself.
    tag, count, commit, dirty = re.fullmatch(r"(.*?)(?:-(\d+)-(g[0-9a-f]+))?(-dirty)?", tag).groups()
    if not re.fullmatch(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?", tag):
        fail("the Git tag %s is not a semantic version such as v0.1.0" % tag)
    extra = ([count, commit] if count else []) + (["dirty"] if dirty else [])
    return "gluur-%s-%s.img" % (device, "+".join([tag[1:]] + ([".".join(extra)] if extra else [])))


def main():
    args = sys.argv[1:]
    test = "--test" in args
    args = [a for a in args if a != "--test"]
    if any(a.startswith("-") for a in args) or not (len(args) == 2 or len(args) == 3 and not test):
        sys.exit("usage: build-image.sh INPUTS DEVICE [FOLDER]\n       build-image.sh --test INPUTS OUTPUT.img")
    if test:
        output = args[1]
    else:
        output = os.path.join(args[2] if len(args) == 3 else os.path.join(HERE, "..", "out"), image_name(args[1]))
        output = os.path.normpath(output)
    inputs = Inputs(args[0])
    notes, warnings = [], []

    # What starts the board
    fip = inputs.file("fip.bin")
    if not fip.startswith(b"CVBL01\n") and not test:
        fail("fip.bin is not a boot loader for this chip")
    if len(fip) > FIP_MAX:
        fail("fip.bin has %d bytes; known ones have about half a million" % len(fip))
    boot = inputs.file("boot.sd")
    try:
        release = fit.check(boot)
    except fit.Error as e:
        fail("boot.sd: %s" % e)
    notes.append("kernel " + release)

    # The system
    archives = glob.glob(os.path.join(glob.escape(args[0]), "gluur-alpine-*.tar.gz"))
    if len(archives) != 1:
        fail("there must be one gluur-alpine-*.tar.gz in the inputs, found %d" % len(archives))
    try:
        root, time = root_entries(inputs.file(os.path.basename(archives[0])))
    except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
        fail("%s is damaged: %s" % (os.path.basename(archives[0]), e))

    def add(path, content, mode=0o644):
        parent = os.path.dirname(path)
        if parent != "/" and parent not in root:
            add(parent, None, 0o755)
        root[path] = (stat.S_IFREG | mode, content) if content is not None else (stat.S_IFDIR | mode, b"")

    modules = inputs.tree("modules")
    names = sorted({m.split("/")[0] for m in modules})
    if names != [release]:
        fail("boot.sd has kernel %s, modules/ has %s" % (release, ", ".join(names) or "nothing"))
    for name, data in modules.items():
        if name.endswith(".ko") and module_release(name, data) != release:
            fail("%s is for kernel %s, boot.sd has %s" % (name, module_release(name, data), release))
        add("/lib/modules/" + name, data)
    present = {os.path.basename(m) for m in modules}
    for name in "soph_sys.ko", "soph_mipi_rx.ko", "soph_vc_driver.ko", "i2c-gpio.ko", "i2c-algo-bit.ko":
        if name not in present:
            fail("missing in modules/: " + name)
    srtp = inputs.file("nk_srtp.ko", required=False)
    if "nk_srtp.ko" in present:
        if srtp:
            fail("nk_srtp.ko is in modules/ and beside it; keep one")
    elif srtp:
        if module_release("nk_srtp.ko", srtp) != release:
            fail("nk_srtp.ko is for kernel %s, boot.sd has %s" % (module_release("nk_srtp.ko", srtp), release))
        add("/lib/modules/%s/extra/nk_srtp.ko" % release, srtp)
    else:
        warnings.append("no nk_srtp.ko: encryption in software, fewer pictures over WebRTC")

    # Files in the inputs win over those of this repository.
    encoder = inputs.tree("fw_vcodec")
    if inputs.has("coda980.bin"):
        encoder["coda980.bin"] = inputs.file("coda980.bin")
    for name, key in ("coda980.bin", "coda980.bin"), ("monet.bin", "fw_vcodec/monet.bin"):
        if name not in encoder:
            encoder[name] = read(os.path.join(FIRMWARE, name))
            inputs.sums[key] = hashlib.sha256(encoder[name]).hexdigest()
    for name in sorted(encoder):
        add("/usr/share/fw_vcodec/" + name, encoder[name])
    wireless = Inputs(FIRMWARE).tree("lib-firmware")
    listed = dict(reversed(line.split()) for line in read(os.path.join(FIRMWARE, "SHA256SUMS")).decode().splitlines())
    if {name: hashlib.sha256(data).hexdigest() for name, data in wireless.items()} != listed:
        fail("firmware/sg2002/lib-firmware is not as in SHA256SUMS")
    inputs.sums["firmware/sg2002/SHA256SUMS"] = hashlib.sha256(read(os.path.join(FIRMWARE, "SHA256SUMS"))).hexdigest()
    wireless.update(inputs.tree("firmware"))
    for name in sorted(wireless):
        add("/lib/firmware/" + name, wireless[name])
    # Some builds of the AIC8800 driver look here.
    if "/usr/lib/firmware" not in root and "/usr/lib" in root and stat.S_ISDIR(root["/usr/lib"][0]):
        root["/usr/lib/firmware"] = stat.S_IFLNK | 0o777, b"/lib/firmware"

    rust = inputs.has("server/gluur")
    if rust and inputs.has("server/NanoKVM-Server"):
        fail("server/gluur and server/NanoKVM-Server: keep one")
    program = "server/gluur" if rust else "server/NanoKVM-Server"
    server = inputs.file(program)
    if not is_riscv(server):
        fail(program + " is not a riscv64 program")
    usb_id = (inputs.file("usb-id", required=False) or b"").decode().strip().lower()
    private = inputs.file("private-image", required=False)
    if usb_id and not re.fullmatch(r"(?!0000)[0-9a-f]{4}:[0-9a-f]{4}", usb_id):
        fail("usb-id must be like 1234:abcd")
    if usb_id and not rust:
        fail("usb-id is only for the Rust server")
    if usb_id and is_test_number(usb_id) and not private:
        fail("%s is a USB number for private tests and may not be in a released image" % usb_id)
    preset = re.findall(r"^gluur_usb_id=(.*)$", root["/etc/conf.d/gluur"][1].decode(), re.M)
    if any(preset):
        fail("the archive has a USB number already; use the input usb-id")
    if rust:
        use_rust_server(root, add, server, usb_id)
        notes.append("Rust server")
    else:
        add("/kvmapp/server/NanoKVM-Server", server, 0o755)
        web = inputs.tree("server/web")
        if "index.html" not in web:
            fail("missing in the inputs: server/web/index.html")
        for name, data in web.items():
            add("/kvmapp/server/web/" + name, data)

    # Nothing secret, and nothing that has to be different on each device
    for path in root:
        if re.search(r"/etc/ssh/ssh_host_|/root/\.ssh|/etc/kvm/.|/authorized_keys$|^/device_key$|"
                     r"/etc/(wpa_supplicant|hostapd)\.conf$", path):
            fail("must not be in an image: " + path)
    shadow = root["/etc/shadow"][1].decode()
    if any(not re.match(r"[^:]+:[*!]:", line) for line in shadow.splitlines()):
        fail("an account in the archive can log in with a password")
    for path, (mode, content) in root.items():
        if stat.S_ISREG(mode) and b"-----BEGIN" in content and re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\n[A-Za-z0-9+/]{40}", content):
            fail("private key in " + path)

    # The first partition
    flags = (inputs.file("flags", required=False) or b"").decode().split()
    for flag in flags:
        if flag not in FLAGS:
            fail("unknown flag %s; known: %s" % (flag, " ".join(FLAGS)))
    keys = inputs.file("authorized_keys", required=False)
    described = public_keys(keys) if keys else []

    text = ["Gluur SD card image", "kernel: " + release]
    if test:
        text.append("TEST ONLY: made with stand-ins, does not start a board")
    if private:
        text.append("PRIVATE IMAGE: do not release")
    if usb_id:
        text.append("USB number: " + usb_id)
    text += ["flags: " + (" ".join(flags) or "none")]
    text += ["login key: " + k for k in described] or ["login key: none"]
    text += ["", "sha256 of the inputs:"] + ["%s  %s" % (v, k) for k, v in sorted(inputs.sums.items())]
    manifest = ("\n".join(text) + "\n").encode()
    identity = hashlib.sha256(manifest + b"layout 3").digest()
    version = "gluur-" + identity.hex()[:12]
    add("/etc/gluur-image", (version + "\n").encode())
    add("/usr/share/gluur/manifest.txt", manifest)

    first = [("fip.bin", fip), ("boot.sd", boot), ("ver", (version + "\n").encode()), ("manifest.txt", manifest)]
    first += [(flag, b"") for flag in flags]
    if keys:
        first.append(("authorized_keys", keys))
    try:
        p1, free = fat16.make(P3_START - P1_START, "boot", first)
        # Lines end as Windows wants it; other editors do not mind.
        p3, _ = fat16.make(P3_SIZE // SECTOR, "GLUUR", [
            (name, read(os.path.join(CARD, name)).replace(b"\n", b"\r\n")) for name in ("README.txt", "gluur.toml.example")],
            0x474c4346)
    except ValueError as e:
        fail(str(e))
    if free < len(boot) + (1 << 20):
        warnings.append("no room for a second boot.sd on the first partition")

    # Together
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    part = output + ".p2"
    try:
        ext4.make(part, P2_FILLED, "rootfs", str(uuid.UUID(bytes=identity[:16], version=4)), time, root)
        mbr = bytearray(512)
        mbr[440:444] = identity[16:20]
        mbr[446:462] = partition(True, 0x0c, P1_START, P3_START - P1_START)
        mbr[462:478] = partition(False, 0x83, P2_START, P2_END // SECTOR - P2_START)
        mbr[478:494] = partition(False, 0x0e, P3_START, P3_SIZE // SECTOR)
        mbr[510:] = b"\x55\xaa"
        total = hashlib.sha256()
        with open(output, "wb") as out, open(part, "rb") as p2:
            def put(data):
                total.update(data)
                if data.count(0) == len(data):
                    out.seek(len(data), os.SEEK_CUR)  # a hole
                else:
                    out.write(data)
            put(bytes(mbr))
            put(p1)
            put(p3)
            while chunk := p2.read(1 << 20):
                put(chunk)
            out.truncate(out.tell())
    finally:
        if os.path.exists(part):
            os.remove(part)
    with open(output + ".sha256", "w") as f:
        f.write("%s  %s\n" % (total.hexdigest(), os.path.basename(output)))
    with open(output + ".manifest.txt", "wb") as f:
        f.write(manifest)

    print("%s  %s" % (total.hexdigest(), output))
    print("%s, %s, %d MB" % (version, ", ".join(notes), os.path.getsize(output) >> 20))
    print("first partition: %d KB free" % (free >> 10))
    for flag in flags:
        print("flag %s: %s" % (flag, FLAGS.get(flag, "Wi-Fi drivers are not loaded")))
    for w in warnings:
        print("WARNING: " + w)
    if private:
        print("WARNING: PRIVATE IMAGE, do not release it" + (" (USB number %s)" % usb_id if usb_id else ""))
    if test:
        print("WARNING: TEST ONLY, does not start a board")
    if described:
        print("*" * 72)
        print("ANYONE WITH ONE OF THESE KEYS CAN LOG IN AS ROOT ON EVERY DEVICE")
        print("STARTED FROM THIS IMAGE. Do not publish it.")
        for k in described:
            print("  " + k)
        print("*" * 72)
    else:
        print("no authorized_keys: SSH is off until the configuration partition or the web page switches it on")


if __name__ == "__main__":
    main()
