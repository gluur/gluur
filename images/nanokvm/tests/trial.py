#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""A whole card with two systems in QEMU, from U-Boot on: a trial that the server does not confirm, one that is confirmed, broken and hanging ones.

    images/nanokvm/tests/trial.py UBOOT KERNEL IMAGE KEY WORK

UBOOT is u-boot.bin from uboot.sh. KERNEL is a kernel (Image) with the drivers of start.py and SOFT_WATCHDOG inside; it takes the place
of the one in IMAGE. IMAGE was made with KEY.pub as authorized_keys. System b is a copy of system a with another version. The
server of a system on trial does nothing here, so that the guard has to act; update.py has the real one. The trial
ends after TRIAL seconds here and not after 15 minutes. QEMU=COMMAND names another program than qemu-system-riscv64.

This proves nothing about the boot loader on the card, the watchdog of the chip, and the kernel of the board.
"""
import http.client
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import fat16  # noqa: E402
import fit  # noqa: E402
import kernel  # noqa: E402
import mark  # noqa: E402
import squashfs  # noqa: E402
import start  # noqa: E402
import uboot  # noqa: E402

TRIAL = 220
# The server restarts a system on trial at once if it cannot read the version.
VERSIONS = {"a": "1.0.0", "b": "2.0.0"}
UNMOUNT = 20  # seconds, for an emulated computer
QEMU = [word for word in uboot.QEMU if word != "-no-reboot"]
GB = 1 << 30
MUTE = {"/usr/bin/gluur": b"#!/bin/sh\n[ \"$1\" != import-config ] || exit 0\nexec sleep 100000\n"}  # a server that says nothing


def fail(text):
    sys.exit("FAIL: " + text)


class Device:
    def __init__(self, program, disk, key, network=()):
        """network: more options for QEMU, which give the system the network "card" in place of the plain one"""
        self.disk, self.key, self.console, self.known = disk, key, disk + ".console", disk + ".known"
        self.port, self.web = start.free_port(), start.free_port()
        self.seen, self.end = 0, ""  # how much of the console was looked at, and what the system before this start said at its end
        open(self.console, "w").close()
        if os.path.exists(self.known):
            os.remove(self.known)
        self.process = subprocess.Popen(
            QEMU + ["-serial", "file:" + self.console, "-kernel", program, "-device", "sdhci-pci", "-device", "sd-card,drive=card",
                          "-drive", "id=card,if=none,format=raw,file=" + disk,
                          "-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:%d-:22,hostfwd=tcp:127.0.0.1:%d-:443" % (self.port, self.web),
                          *network, "-device", "virtio-net-pci,netdev=%s,romfile=" % ("card" if network else "n")], stdin=subprocess.DEVNULL)

    def text(self):
        with open(self.console, errors="replace") as f:
            return f.read()

    def run(self, command, check=True):
        r = subprocess.run(["ssh", "-F", "none", "-i", self.key, "-p", str(self.port), "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                            "-o", "BatchMode=yes", "-o", "ConnectTimeout=60", "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + self.known,
                            "root@127.0.0.1", command], text=True, stdin=subprocess.DEVNULL, timeout=120, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if check and r.returncode:
            fail("%s: %s%s" % (command, r.stdout, r.stderr))
        return r.stdout if r.returncode == 0 else None

    def restart(self, before=":"):
        """The command ends before the system does; otherwise SSH would wait for an answer from the next system."""
        self.run(before + "; sync; (sleep 2; reboot) < /dev/null > /dev/null 2>&1 &")

    def starts(self, what, system, how, limit=400, page=True, version=None):
        """Waits for the next start: the choice of U-Boot, what Linux got, and the page, or only SSH."""
        begin = time.time()

        def note(text):
            with open(os.path.splitext(self.disk)[0] + ".tries", "a") as f:
                f.write("%s, %d s: %s\n" % (what, time.time() - begin, text))

        def late():
            if time.time() - begin > limit or self.process.poll() is not None:
                said = self.process.poll() is None and self.run("logread | grep gluur: | tail -n 25", check=False)
                fail("%s: no start in time\n%s" % (what, said or self.text()[-3000:]))
            time.sleep(1)
        steps = {}  # of the end of the system before: when they were seen, to a second
        while not (found := re.search(r"Kernel command line: (.*)\n", self.text()[self.seen:])):
            for step in "Unmounting /data", "The system is going down", "Restarting system":
                if step in self.text()[self.seen:]:
                    steps.setdefault(step, time.time())
            late()
        if len(steps) == 3:
            unmount, down, off = steps.values()
            print("    before %s: /data unmounted in %d s, switched off %d s later" % (what, down - unmount, off - down), flush=True)
            if down - unmount > UNMOUNT:
                fail("%s: the system before took %d s to unmount /data" % (what, down - unmount))
        self.end = self.text()[self.seen:][:found.start()]
        self.seen += found.end()
        took = time.time() - begin
        note("the kernel runs")
        line = found.group(1)
        if "gluur.system=%s gluur.start=%s" % (system, how) not in line:
            fail("%s: started with %s" % (what, line))
        if not page:
            return took
        # A question before the network is there would hang in QEMU for minutes.
        while "Completing the start log" not in self.text()[self.seen:]:
            late()
        note("the start is complete")
        time.sleep(3)
        while True:
            answer = seen = None
            try:
                answer = self.run("test -e /run/gluur/started && cat /proc/cmdline /etc/gluur-system-version", check=False)
                if answer:
                    seen = "ssh" if page == "ssh" else start.ask(self.web, "GET", "/")[0]
            except (OSError, http.client.HTTPException, subprocess.TimeoutExpired) as e:
                seen = "%s: %s" % (type(e).__name__, str(e)[-200:])
            note("%s %s" % (answer and answer.split()[-1], seen))
            if answer and seen in ("ssh", 200):
                break
            late()
        if "gluur.system=%s " % system not in answer or answer.split()[-1] != (version or VERSIONS[system]):
            fail("%s: another system runs: %s" % (what, answer))
        if "Read-only file system" in self.text() + self.run("logread; cat /run/openrc/rc.log 2> /dev/null; dmesg"):
            fail("%s: something wants to write to the system: %s" % (what, self.run("logread; dmesg | grep -B3 Read-only")))
        return took

    def mark(self):
        """(system that is kept, whether the other one starts once)"""
        with open(self.disk, "rb") as f:
            copies = []
            for sector in mark.FIRST, mark.SECOND:
                f.seek(sector * 512)
                copies.append(mark.unpack(f.read(512)))
        return max((c for c in copies if c), key=lambda c: c[0])[1:]

    def tried(self):
        """Whether the mark that counts says that the other system was started once: then U-Boot shows that an update did not stay"""
        with open(self.disk, "rb") as f:
            copies = []
            for sector in mark.FIRST, mark.SECOND:
                f.seek(sector * 512)
                data = f.read(512)
                copies.append((mark.unpack(data), b"\0gluur_tried=yes\0" in data))
        return max((c for c in copies if c[0]), key=lambda c: c[0][0])[1]

    def is_mark(self, what, *want):
        got = self.mark()
        if got != want:
            fail("%s: the mark says %s, not %s" % (what, got, want))

    def quiet(self, what, seconds):
        """No restart for this time"""
        time.sleep(seconds)
        if "Kernel command line" in self.text()[self.seen:] or "U-Boot" in self.text()[self.seen:]:
            fail(what + ": it restarted")

    def off(self):
        self.process.kill()
        self.process.wait()


def for_qemu(linux, board, work):
    """The boot.sd of a board or an image, with our kernel and the device tree of QEMU in it"""
    linux = kernel.fitting(linux, board)
    kernel.check(linux, board)
    dtb = os.path.join(work, "machine.dtb")
    subprocess.run(QEMU + ["-machine", "dumpdtb=" + dtb], check=True, stderr=subprocess.DEVNULL)
    if os.path.getsize(board) > 64 << 20:
        tree = fit.nodes(common.kernel(board))
    else:
        with open(board, "rb") as f:
            tree = fit.nodes(f.read())
    for node, path in ("/images/kernel-1", linux), ("/images/fdt-sg2002_licheervnano_sd", dtb):
        with open(path, "rb") as f:
            tree[node]["data"] = f.read()
    return common.write_fit(tree)


class Card:
    """A card with the image on it, with our kernel for QEMU in both places, and with another system in each"""

    def __init__(self, linux, image, work, name, words):
        """words: more for the command line of Linux"""
        self.image, self.disk = image, os.path.join(work, name + ".disk")
        common.copy(image, self.disk)
        os.truncate(self.disk, 4 * GB)
        self.files = common.system(image)
        del self.files["/"]
        self.kernel = for_qemu(linux, image, work)
        for at in common.KERNEL, common.KERNEL_B:
            self.place(at, self.kernel)
        # The first partition again: Linux writes to the serial port that these tests read, and gets more words
        boot = start.fat_files(self.disk)
        boot["uEnv.txt"] = boot["uEnv.txt"].rstrip(b"\0") + b"consoledev=ttyS0\nothbootargs=earlycon=sbi loglevel=6 %s\n\0" % words.encode()
        boot["fip.bin"] = b"not needed here"
        self.place(512, fat16.make(65535, "boot", list(boot.items()))[0])

    def place(self, at, data):
        with open(self.disk, "r+b") as f:
            f.seek(at)
            f.write(data)

    def bytes(self, at, size):
        with open(self.disk, "rb") as f:
            f.seek(at)
            return f.read(size)

    def make(self, version, change=None):
        """The system again, with a version and changes: path -> content"""
        new = dict(self.files)
        for path, data in {"/etc/gluur-system-version": version.encode() + b"\n", **(change or {})}.items():
            new[path] = new.get(path, (0o100644,))[0], data
        return squashfs.make(new, common.time_of(self.image))

    def system(self, name, change=None):
        self.place(common.SYSTEM if name == "a" else common.SYSTEM_B, self.make(VERSIONS[name], change))


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    card = Card(linux, image, work, "trial", "gluur.limit=%d" % TRIAL)
    disk, files, place, system = card.disk, card.files, card.place, card.system
    system("a")
    system("b", MUTE)
    begin = last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    device = Device(program, disk, key)
    try:
        device.starts("first start", "a", "kept")
        keys = device.run("cat /var/lib/gluur/ssh/*.pub")
        if not re.search(r"^/dev/mmcblk0p9 /data ", device.run("grep ' /data ' /proc/mounts || :"), re.M):
            time.sleep(20)
        device.run("echo kept > /data/file; echo kept > /var/lib/gluur/file; sync")
        device.quiet("the kept system", TRIAL + 30)
        ok("the image starts from U-Boot, and the guard leaves a kept system alone")

        # The firewall, in this kernel. What it drops takes the 3 seconds of nc. On port 80 is the server's way to HTTPS, if it has one;
        # without it the port refuses at once.
        plain = "open" if b"--http-port" in files["/usr/bin/gluur"][1] else "closed"
        said = device.run("""for port in 80 443; do for user in gluur-look gluur-web; do
            begin=$(cut -d . -f 1 /proc/uptime); su -s /bin/sh $user -c "echo x | nc -w 3 127.0.0.1 $port" > /dev/null 2>&1 && how=open || how=closed
            [ $(($(cut -d . -f 1 /proc/uptime) - begin)) -lt 2 ] || how=dropped; echo "$user $port $how"; done; done""")
        if said.splitlines() != ["gluur-look 80 dropped", "gluur-web 80 " + plain, "gluur-look 443 open", "gluur-web 443 open"]:
            fail("the firewall: " + said)
        if plain == "open":
            # As a browser does: the server may drop a question whose sender has already closed its side.
            said = device.run("(printf 'GET /a?b=1 HTTP/1.1\\r\\nHost: gluur.local\\r\\n\\r\\n'; sleep 2) | nc -w 5 127.0.0.1 80")
            if not re.match(r"HTTP/1\.1 307 ", said) or "\nlocation: https://gluur.local/a?b=1\n" not in said.replace("\r", "").lower():
                fail("port 80: " + said)
            print("    port 80 leads to the same address over HTTPS", flush=True)
        ok("the firewall drops what gluur-look sends to port 80, not to 443, and leaves gluur-web alone")

        device.restart("gluur-card mark a yes")
        device.starts("trial", "b", "trial", page="ssh")
        device.is_mark("during the trial", "a", False)
        if device.run("cat /var/lib/gluur/ssh/*.pub") != keys or device.run("cat /data/file /var/lib/gluur/file") != "kept\nkept\n":
            fail("the second system has other settings")
        if not device.tried():
            fail("the mark does not say that the other system was started")
        device.starts("not confirmed, for a moment", "a", "kept", TRIAL + 300, page=False)
        time.sleep(4)
        if not device.tried():
            fail("U-Boot says only once that the update did not stay, but nobody could see it")
        device.off()
        end, device = device.end, Device(program, disk, key)
        took = device.starts("not confirmed", "a", "kept")
        device.end = end
        if device.tried():
            fail("U-Boot would say at each start that the update did not stay")
        device.is_mark("after the trial", "a", False)
        if "Requesting system reboot" not in device.end or "ERROR" in device.end:
            fail("the restart was not in order: " + device.end[-3000:])
        ok("a trial that the server does not confirm: back in the kept system, also when the plug is pulled then. The mark says so until the server starts. Both systems have the same settings, keys and /data")

        device.restart("gluur-card mark a yes")
        device.starts("second trial", "b", "trial", page="ssh")
        device.run("gluur-card mark b no; touch /run/gluur-system-stays")  # what the server does
        device.quiet("a confirmed trial", TRIAL + 60)
        device.restart()
        device.starts("after the confirmed trial", "b", "kept", page="ssh")
        ok("a confirmed trial stays, also after a restart")

        # Pulling the plug during a trial
        device.restart("gluur-card mark b yes")
        device.starts("third trial", "a", "trial", page=False)
        time.sleep(5)
        device.off()
        device = Device(program, disk, key)
        device.starts("after the plug", "b", "kept", page="ssh")
        ok("the plug is pulled during a trial: the kept system starts")

        # A system that cannot be mounted: the kernel stops, and restarts after 10 seconds.
        place(common.SYSTEM, b"\x5a" * (1 << 20))
        device.restart("gluur-card mark b yes")
        device.starts("broken system", "a", "trial", page=False)
        took = device.starts("after the broken system", "b", "kept", page="ssh")
        if "Kernel panic" not in device.text():
            fail("no panic")
        ok("a system that cannot be mounted: the kept one starts %d s later" % took)

        # A kernel with a wrong bit: U-Boot goes on with the other one at once.
        with open(disk, "rb") as f:
            f.seek(common.KERNEL + (5 << 20))
            byte = f.read(1)
        place(common.KERNEL + (5 << 20), bytes((byte[0] ^ 1,)))
        device.restart("gluur-card mark b yes")
        device.starts("broken kernel", "b", "kept", page="ssh")
        place(common.KERNEL + (5 << 20), byte)
        ok("a kernel with one wrong bit: the kept system starts at once")

        # A restart that hangs: init waits for ever, and the guard ends that.
        table = files["/etc/inittab"][1]
        line = next(one for one in table.splitlines() if one.startswith(b"::shutdown:") and b"openrc" in one)
        system("a", {"/etc/inittab": table.replace(line, b"::shutdown:/bin/sleep 100000"), **MUTE})
        device.restart("gluur-card mark b yes")
        device.starts("hangs at the end", "a", "trial", page="ssh")
        took = device.starts("after the hanging end", "b", "kept", TRIAL + 400, page="ssh")
        ok("a trial whose restart hangs: by force, after %d s" % took)

        # A service that does not stop
        system("a", {"/etc/init.d/gluur-mdns": files["/etc/init.d/gluur-mdns"][1] + b"\nstop() { sleep 100000; }\n", **MUTE})
        device.restart("gluur-card mark b yes")
        device.starts("a service that hangs", "a", "trial", page="ssh")
        begin_of_end = time.time()
        device.restart()
        device.starts("after the hanging service", "b", "kept", 400, page=False)
        took = time.time() - begin_of_end
        ok("reboot with a service that does not stop: %d s" % took)
        time.sleep(60)

        # Everything stops: here only the guard, which is what the watchdog sees.
        device.run("test -c /dev/watchdog && pkill -STOP -f 'gluur-card guard'")
        took = device.starts("the watchdog", "b", "kept", 200, page="ssh")
        ok("nobody feeds the watchdog: restart after %d s" % took)
        device.run("pkill -KILL -f 'gluur-card guard'")
        device.quiet("the guard was killed", 90)
        if not device.run("pgrep -f 'gluur-card guard'"):
            fail("the guard does not come back")
        ok("the guard was killed: init starts it again, and it goes on")
    finally:
        device.off()
        with open(os.path.join(work, "trial.console"), "w") as f:
            f.write(device.text())
    logs = common.start_logs(disk)
    if not any("gluur.system=a" in t for t in logs) or not any("gluur.system=b" in t for t in logs):
        fail("start logs of both systems")
    print("    all: %d s" % (time.time() - begin))


if __name__ == "__main__":
    main()
