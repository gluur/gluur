#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Does a finished image have everything that images/nanokvm/features promises, or for the NanoKVM Lite images/nanokvm-lite/features?

    images/nanokvm/tests/features.py IMAGE                 looks at the files in the image
    images/nanokvm/tests/features.py IMAGE KERNEL WORK     also starts it once in QEMU; KERNEL and WORK as for start.py

Each feature has a check here. All are tried, also after one that is missing. A start needs debugfs from e2fsprogs. That a file is there
does not prove that the hardware works with it.
"""
import calendar
import hashlib
import json
import os
import re
import stat
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path[:0] = [HERE, os.path.join(TOP, "lib")]
import common  # noqa: E402
import define  # noqa: E402
import fat16  # noqa: E402
import kernel  # noqa: E402
import parts  # noqa: E402
import start  # noqa: E402

sys.path.append(os.path.join(HERE, ".."))
import mark  # noqa: E402

ROLES = {"web": 8101, "video": 8102, "input": 8103, "drive": 8104, "net": 8105, "screen": 8106, "look": 8107, "acme": 8108}
CHECKS, LIVE = {}, set()


class Missing(Exception):
    pass


def check(name, live=False):
    """Registers the check of a feature. A live one also gets what a start showed, or None without a start."""
    def add(f):
        CHECKS[name] = f
        if live:
            LIVE.add(name)
        return f
    return add


def need(ok, text):
    if not ok:
        raise Missing(text)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


SLUGS = {"nanokvm": b"auto", "nanokvm-lite": b"none"}  # and the display for the boot loader


def lines(path):
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f if line.strip() and not line.startswith("#")]


class Card:
    """The files of an image"""

    def __init__(self, image):
        self.image = image
        self.boot = start.fat_files(image)
        with open(image, "rb") as f:
            f.seek(common.SETTINGS)
            self.head = f.read(512)
            f.seek(common.SETTINGS)
            self.settings = fat16.read(f.read(16 << 20)) if self.head[510:] == b"\x55\xaa" else {}
        self.sums = {name: value for value, name in (line.split(None, 1) for line in lines(os.path.join(TOP, "firmware", "sg2002", "SHA256SUMS")))}
        self.manifest = self.boot.get("manifest.txt", b"").decode()
        self.system = common.system(image)
        found = re.search(r"^kernel: (\S+)$", self.manifest, re.M)
        need(found and self.file("/etc/passwd"), "this is no NanoKVM image")
        self.modules = "/lib/modules/%s/" % found.group(1)
        mark = self.file("/etc/gluur-board")
        need(mark in (b"", b"nanokvm-lite\n") and bool(mark) == ("/etc/gluur-board" in self.system), "an unknown board in /etc/gluur-board")
        found = [s for s in SLUGS if "\nfor: %s\n" % ", ".join(define.load(s).IMAGE.boards) in self.manifest]
        need(len(found) == 1 and (found[0] == "nanokvm-lite") == bool(mark), "the manifest is for another board than the system")
        self.definition = define.load(found[0])
        screens = [line for line in self.boot.get("uEnv.txt", b"").split(b"\n") if line.startswith(b"gluur_screen=")]
        need(screens == [b"gluur_screen=" + SLUGS[found[0]]], "the boot loader gets another display: %s" % screens)

    def file(self, path):
        return self.system.get(path, (0, b""))[1]

    def names(self, folder):
        return {os.path.basename(p) for p in self.system if os.path.dirname(p) == folder and p != "/"}

    def has(self, *paths):
        for path in paths:
            need(self.names(os.path.dirname(path) or "/") & {os.path.basename(path)}, "no " + path)

    def driver(self, *names):
        for name in names:
            need(self.file(self.modules + name)[:4] == b"\x7fELF", "no driver " + name)

    def firmware(self, start_of_name, least):
        """All files of firmware/sg2002 whose name starts so, as in SHA256SUMS"""
        to = {"fw_vcodec/": "/usr/share/fw_vcodec/", "lib-firmware/": "/lib/firmware/"}
        listed = [n for n in self.sums if n.startswith(start_of_name)]
        need(len(listed) >= least, "only %d files %s in SHA256SUMS" % (len(listed), start_of_name))
        for name in listed:
            place = next(v + name[len(k):] for k, v in to.items() if name.startswith(k))
            need(sha256(self.file(place)) == self.sums[name], "%s is not there, or another one" % place)

    def loads(self, *words, script="kmod"):
        script = self.file("/usr/lib/gluur/" + script).decode()
        for word in words:
            need(word in script, "nothing loads or finds " + word)


@check("page", live=True)
def page(card, seen):
    need(card.file("/usr/bin/gluur")[:4] == b"\x7fELF", "no server")
    card.has("/etc/runlevels/default/gluur")
    need(not seen or "<html" in seen["page"].lower(), "no page")


@check("first-administrator", live=True)
def first_administrator(card, seen):
    if seen:
        need(seen["first"] < 300 and seen["login"] < 300, "the first visitor cannot become administrator: %(first)d, login %(login)d" % seen)
        need(seen["second"] >= 400, "a second visitor becomes administrator")


@check("name", live=True)
def name_in_network(card, seen):
    card.has("/usr/sbin/avahi-daemon", "/usr/lib/gluur/mdns", "/etc/runlevels/default/gluur-mdns")
    need(not seen or "gluur" in seen["names"], "announced: %s" % (seen and seen["names"]))
    need(not seen or None not in seen["look_up"].values(), "no answer for the name: %s" % (seen and seen["look_up"]))


@check("shown-name")
def shown_name(card):
    need("--name-file /run/gluur-name" in card.file("/usr/lib/gluur/server-run").decode(), "the server does not know the name")
    need("NAME=/run/gluur-name" in card.file("/usr/lib/gluur/mdns").decode(), "nobody writes the name")


@check("own-name")
def own_name(card):
    need("--hostname-file /run/gluur-hostname-default" in card.file("/usr/lib/gluur/server-run").decode(), "the server does not offer it")
    need(b"DEFAULT=/run/gluur-hostname-default" in card.file("/usr/lib/gluur/identity"), "nobody writes the name that the device has by itself")
    need("identity name" in card.file("/usr/lib/gluur/system-apply").decode(), "the system does not take another name")
    need(b"/api/hostname" in card.file("/usr/bin/gluur"), "the server has no such setting")


@check("factory-reset")
def factory_reset(card):
    card.has("/usr/lib/gluur/factory-reset", "/usr/lib/gluur/reset.sh")
    need("factory-reset start" in card.file("/usr/lib/gluur/state").decode(), "nothing erases at the start")
    need("factory-reset take" in card.file("/usr/lib/gluur/system-apply").decode(), "the system does not take the wish of the server")


@check("ssh-off", live=True)
def ssh_off(card, seen):
    card.has("/usr/sbin/sshd", "/usr/lib/gluur/ssh")
    need(not card.names("/root/.ssh"), "a key in /root/.ssh")
    need(not seen or not seen["ssh"], "SSH answers in a new device")


@check("ssh-login")
def ssh_login(card):
    card.has("/usr/lib/gluur/system-changed", "/usr/lib/gluur/system-apply", "/etc/runlevels/default/gluur-ssh")
    need(card.file("/etc/shadow") == b"../run/gluur-shadow", "/etc/shadow is no link to a file that can change")
    need("root:*:" in card.file("/usr/share/gluur/shadow").decode(), "root is not locked in the system")
    need(re.search(r"^::respawn:/usr/lib/gluur/system-apply serve$", card.file("/etc/inittab").decode(), re.M), "nothing applies a change")
    need("--system-changed /usr/lib/gluur/system-changed" in card.file("/usr/lib/gluur/server-run").decode(), "the server does not tell about a change")
    need(re.search(r"^gluur_system=/var/lib/gluur/state/system$", card.file("/etc/conf.d/gluur").decode(), re.M), "it is switched off")
    need(b"--system-settings" in card.file("/usr/bin/gluur"), "this server cannot switch SSH")
    need(re.search(r"^gluur_system_keys=/boot/authorized_keys$", card.file("/etc/conf.d/gluur").decode(), re.M), "the server does not hear of keys in the image")
    need(b"--system-keys" in card.file("/usr/bin/gluur"), "this server does not know keys in the image")


@check("settings")
def settings(card):
    need(card.head[43:54] == b"GLUUR      ", "no volume GLUUR")
    wanted = []
    for name in "README.txt", "gluur.toml.example":
        with open(os.path.join(HERE, "..", "card", name), "rb") as f:
            wanted.append(f.read().replace(b"\n", b"\r\n"))
    need(sorted(card.settings.values()) == sorted(wanted), "not only the text and the example on GLUUR: %s" % sorted(card.settings))
    card.has("/usr/lib/gluur/config", "/etc/runlevels/boot/gluur-config")


@check("data", live=True)
def data(card, seen):
    card.has("/usr/lib/gluur/data", "/etc/runlevels/default/gluur-data", "/data")
    if seen:
        need(re.search(r"^/dev/mmcblk0p9 .* /data$", seen["log"], re.M), "/data is not mounted")
        status, text = seen["ask"]["/api/images"]
        need(status == 200 and json.loads(text)["free"] > 1 << 30, "the server has no room for images: %d %s" % (status, text))


@check("accounts", live=True)
def accounts(card, seen):
    users, secrets = card.file("/etc/passwd").decode().splitlines(), card.file("/usr/share/gluur/shadow").decode().splitlines()
    for role, number in ROLES.items():
        need(any(re.fullmatch("gluur-%s:x:%d:%d:.*:/sbin/nologin" % (role, number, number), u) for u in users), "no account gluur-%s with number %d" % (role, number))
        need(any(s.startswith("gluur-%s:!:" % role) for s in secrets), "gluur-%s is not locked" % role)
    if seen:
        # The names are cut off in the list of processes.
        running = set(re.findall(r"^ *\d+ (gluur-\w+) +\d+ gluur$", seen["log"], re.M))
        absent = {"video", "look", "acme"} | (set() if "screen" in define.features(card.definition) else {"screen"})
        need("screen" not in absent or not any("gluur-screen".startswith(r) for r in running), "a part for a display runs")
        for role in set(ROLES) - absent:  # one ends without the hardware, the others run only while they have something to do
            need(any(("gluur-" + role).startswith(r) for r in running), "the part %s does not run under its account: %s" % (role, sorted(running)))


@check("video")
def video(card):
    names = "soph_sys", "soph_base", "soph_mipi_rx", "soph_vi", "soph_vpss", "soph_vcodec", "soph_vc_driver"
    card.driver(*("extra/%s.ko" % n for n in names))
    card.loads(*names)


@check("h264")
def h264(card):
    listed = parts.load(os.path.join(HERE, "..", parts.NAME))["h264-firmware"]
    need(sha256(card.file("/usr/share/fw_vcodec/coda980.bin")) == listed["sha256"], "coda980.bin is not our version %s" % listed["version"])


@check("h265")
def h265(card):
    card.firmware("fw_vcodec/monet.bin", 1)


@check("srtp")
def srtp(card):
    card.driver("extra/nk_srtp.ko")
    card.loads("nk_srtp", script="server-prepare")


@check("time")
def set_time(card):
    need({"/usr/lib/gluur/time", "/etc/init.d/gluur-time", "/etc/runlevels/default/gluur-time"} <= set(card.system), "nothing sets the clock")
    need(b"ntpd" in card.file("/bin/busybox"), "there is no ntpd")
    card.has("/etc/runlevels/boot/gluur-clock")
    made = calendar.timegm(time.strptime(re.search("^date: (.*) UTC$", card.manifest, re.M).group(1), "%Y-%m-%d %H:%M:%S"))
    need(int(card.file("/usr/share/gluur/date")) >= made > 1798000000, "the clock can start before the date of this version")


@check("screen", live=True)
def screen(card, seen):
    need(b"--screen-first-page" in card.file("/usr/bin/gluur"), "the server has no part for the display")
    need(b"\ngluur-screen:x:8106:8106:" in card.file("/etc/passwd"), "no account gluur-screen")
    card.driver("kernel/drivers/i2c/busses/i2c-gpio.ko", "kernel/drivers/i2c/algos/i2c-algo-bit.ko")
    board = card.file("/usr/lib/gluur/board").decode()
    need("i2c-gpio" in board and "OLED_RST" in board, "nothing prepares the display")
    if seen:
        status, text = seen["ask"]["/api/screen"]
        need(status == 200 and json.loads(text)["possible"], "the page has no settings for the display: %d %s" % (status, text))


@check("boot-screen")
def boot_screen(card):
    text = card.boot.get("uEnv.txt", b"")
    need(b"gluur find" in text and b"gluur show ${gluur_screen} starting" in text, "the boot loader shows nothing")
    need(sha256(card.boot.get("fip.bin", b"")) == card.sums["fip.bin"], "another boot loader, maybe without screens")


@check("no-power")
def no_power(card):
    need(card.file("/etc/gluur-board") == b"nanokvm-lite\n", "the system does not say that it is for the Lite")
    need("marked_board" in card.file("/usr/lib/gluur/board").decode(), "the start does not leave the pins of the buttons alone")
    need("marked_board" in card.file("/usr/lib/gluur/server-run").decode(), "nobody tells the server")
    need(b"nanokvm-lite" in card.file("/usr/bin/gluur"), "the server does not know the NanoKVM Lite")


def aic8800(card, folder, path=""):
    card.driver("extra/aic8800_bsp.ko", "extra/aic8800_fdrv.ko")
    card.firmware("lib-firmware/aic8800_sdio/%s/" % folder, 5)
    card.loads("aic8800_bsp", "aic8800_fdrv", *([path] if path else []))
    if path:
        need(b"parmtype=aic_fw_path:" in card.file(card.modules + "extra/aic8800_bsp.ko"), "the driver looks only in the folder of another chip")


@check("wifi-aic8800d80")
def wifi_d80(card):
    aic8800(card, "aic8800_and_aic8800D80")
    need(b"/lib/firmware/aic8800_sdio/aic8800_and_aic8800D80\0" in card.file(card.modules + "extra/aic8800_bsp.ko"), "the driver looks in another folder")


@check("wifi-aic8800dc")
def wifi_dc(card):
    aic8800(card, "aic8800DC", "aic8800DC")


@check("wifi-aic8800d80x2")
def wifi_d80x2(card):
    aic8800(card, "aic8800D80X2", "aic8800D80X2")


@check("wifi-rtl8733bs")
def wifi_rtl(card):
    card.driver("extra/8733bs.ko")  # with its firmware inside
    card.loads("8733bs")


@check("bluetooth")
def bluetooth(card):
    card.firmware("lib-firmware/rtl_bt/", 2)
    for folder in "aic8800_and_aic8800D80", "aic8800DC", "aic8800D80X2":
        card.firmware("lib-firmware/aic8800_sdio/%s/fw_patch" % folder, 2)


@check("one-server")
def one_server(card):
    need("kvmapp" not in card.names("/"), "there is /kvmapp")
    old = sorted(n for n in card.names("/etc/init.d") if re.match(r"S\d\d", n))
    need(not old, "scripts of the stock system: " + " ".join(old))
    need(b"gluur_server=" not in card.file("/etc/conf.d/gluur"), "a choice between two servers")


@check("two-systems", live=True)
def two_systems(card, seen):
    with open(card.image, "rb") as f:
        def at(place, size):
            f.seek(place)
            return f.read(size)
        marks = [mark.unpack(at(sector * 512, 512)) for sector in (mark.FIRST, mark.SECOND)]
        need(at(common.KERNEL, 4) == b"\xd0\x0d\xfe\xed", "no kernel in the place of system a")
        need(at(common.KERNEL_B, 512) == bytes(512), "something old in the place of the second kernel")
    need([m and m[1:] for m in marks] == [("a", False)] * 2, "the mark says %s" % (marks,))
    need(card.boot.get("uEnv.txt", b"")[-2:] == b"\n\0" and b"gluur.system=" in card.boot["uEnv.txt"], "the boot loader does not choose a system")
    places = {2: (common.SYSTEM, 256), 5: (common.KERNEL, 16), 6: (common.KERNEL_B, 16), 7: (common.SYSTEM_B, 256)}
    found = common.partitions(card.image)
    for number, (start_at, size) in places.items():
        need(found.get(number) == (start_at, size << 20), "partition %d is not where the server expects it: %s" % (number, found.get(number)))
    need(card.file("/etc/gluur-system-version").decode().strip() == re.search("^version: (.*)$", card.manifest, re.M).group(1), "the system does not say its version")
    if seen:
        for part in "kept", "gluur.system=a":
            need(part in seen["log"], "the start log does not say which system runs")


@check("read-only", live=True)
def read_only(card, seen):
    need(" / squashfs ro" in re.sub(r"\s+", " ", card.file("/etc/fstab").decode()), "the system is not mounted read-only")
    card.has("/etc/runlevels/sysinit/gluur-state")
    need(not [p for p in card.system if p.startswith("/var/lib/gluur/")], "something in /var/lib/gluur")
    if seen:
        need(re.search(r"^/dev/(root|mmcblk0p2) .* /$", seen["log"], re.M), "another system is mounted")
        need("GLUUR-STATE" in seen["parts"] and "NOT USED" not in seen["log"] + seen["console"], "no partition for settings")


@check("guard")
def guard(card):
    lines_of = card.file("/etc/inittab").decode().splitlines()
    need("::sysinit:/sbin/gluur-card guard &" in lines_of and "::respawn:/sbin/gluur-card guard" in lines_of, "nothing starts the guard")
    card.has("/sbin/gluur-card")
    if card.modules.startswith("/lib/modules/5."):
        card.driver("extra/soph_wdt.ko")
    else:
        inside = kernel.options(card.image)
        need(all(inside.get(n) == "y" for n in ("DW_WATCHDOG", "SG200X_EARLY_WATCHDOG")), "the kernel has no watchdog, or starts it late")


@check("look", live=True)
def look(card, seen):
    card.has("/sbin/gluur-firewall", "/etc/runlevels/boot/gluur-firewall")
    need("gluur-firewall 8107" in card.file("/etc/init.d/gluur-firewall").decode(), "no limit for the user 8107")
    need(not seen or "It is not limited" not in seen["console"], "the limit did not work")


@check("serial")
def serial(card):
    lines = card.boot.get("uEnv.txt", b"").split(b"\n")
    need(b"consoledev=ttyS1" in lines, "the messages of the start go to another port")
    need("::respawn:/usr/lib/gluur/console" in card.file("/etc/inittab").decode().splitlines(), "nothing asks for a login")
    card.has("/usr/lib/gluur/console")


@check("versions")
def versions(card):
    for name, part in parts.load(os.path.join(HERE, "..", parts.NAME)).items():
        need(re.search("^  %s: .+  %s$" % (re.escape(name), re.escape(part["repository"])), card.manifest, re.M), "nothing about " + name)
    listed = parts.load(os.path.join(HERE, "..", parts.NAME))["alpine"]["version"]
    need(card.file("/usr/share/gluur/alpine-version").decode().strip() == listed, "the system is not alpine %s" % listed)
    # Inside the system there is no date and no boot loader line, see lib/build.py
    inner = "\n".join(line for line in card.manifest.split("\n") if not line.startswith(("date: ", "  boot-loader: ")) and not re.search(r"  (\S+/)?fip\.bin$", line))
    need(card.file("/usr/share/gluur/manifest.txt").decode() == inner, "another manifest in the system")
    for name in "/etc/motd", "/etc/issue":
        text = card.file(name).decode("ascii").lower()
        need("gluur" in text and "welcome to alpine" not in text and "setup-alpine" not in text, name + " is not ours")


def main():
    if len(sys.argv) not in (2, 4):
        sys.exit(__doc__)
    known = {name for slug in SLUGS for name in define.features(define.load(slug))}
    if known != set(CHECKS):
        sys.exit("FAIL: features and checks are not the same: %s" % sorted(known ^ set(CHECKS)))
    try:
        card = Card(sys.argv[1])
    except Missing as e:
        sys.exit("FAIL: %s" % e)
    features = define.features(card.definition)
    seen, broken = None, False
    if len(sys.argv) == 4:
        try:
            seen = start.start(*sys.argv[1:])
        except SystemExit as e:
            print("FAIL  the start: %s" % e)
            broken = True
    missing = []
    for name, text in features.items():
        try:
            CHECKS[name](*((card, seen) if name in LIVE else (card,)))
            print("%s  %-20s %s" % ("part" if name in LIVE and not seen else "ok  ", name, text))
        except Missing as e:
            missing.append(name)
            print("FAIL  %-20s %s: %s" % (name, text, e))
    if not seen:
        print("part: only the files were looked at. With KERNEL and WORK the image is also started.")
    if missing or broken:
        sys.exit("FAIL: missing in the image: " + (", ".join(missing) or "it does not start"))
    print("ok: all %d features%s" % (len(features), "" if seen else ", by their files"))


if __name__ == "__main__":
    main()
