#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The serial port UART1 of the board, /dev/ttyS1, in QEMU: the messages of the start, and a login for root with its password.

    images/nanokvm/tests/console.py UBOOT KERNEL IMAGE WORK

UBOOT, KERNEL and WORK as for trial.py. A login key in IMAGE is taken away. First the card starts with the uEnv.txt of the image. Then the same card
starts with one that names UART0 for the messages, as cards have it that were written before: an update does not change that file, and the login
on UART1 must be there all the same.

The first messages of Linux go through the OpenSBI of QEMU to its first serial port, and on the board to UART1.
"""
import http.client
import os
import re
import socket
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import fat16  # noqa: E402
import start  # noqa: E402
import trial  # noqa: E402
from trial import fail  # noqa: E402

FIRST, SECOND = "correct horse 1: $x\\ \"y\"", "Another-word-2"
OURS = (b"consoledev=", b"othbootargs=")
SPEED = 115200 / 10  # bytes in a second


class Port:
    """The other end of the serial line"""

    def __init__(self, disk):
        self.log, self.path = disk + ".uart1", disk + ".uart1.socket"
        self.line, self.at = None, 0
        open(self.log, "w").close()

    def options(self):
        return ["-chardev", "socket,id=uart1,server=on,wait=off,path=%s,logfile=%s,logappend=on" % (self.path, self.log), "-device", "pci-serial,chardev=uart1"]

    def connect(self):
        self.line = socket.socket(socket.AF_UNIX)
        for _ in range(100):
            try:
                return self.line.connect(self.path)
            except OSError:
                time.sleep(0.1)
        fail("QEMU has no second serial port")

    def text(self):
        with open(self.log, errors="replace") as f:
            return f.read().replace("\r", "")

    def new(self):
        """What came since the last `sees`"""
        return self.text()[self.at:]

    def sees(self, what, words, seconds=60):
        begin = time.time()
        while not (found := re.search(words, self.new())):
            if time.time() - begin > seconds:
                fail("%s: no %r on the serial port, but %r" % (what, words, self.new()[-1500:]))
            self.line.setblocking(False)
            try:
                self.line.recv(65536)  # the log has it
            except BlockingIOError:
                pass
            time.sleep(0.1)
        self.at += found.end()
        return found.group()

    def types(self, text):
        self.line.setblocking(True)
        self.line.sendall(text.encode() + b"\r")

    def tries(self, what, user, password):
        self.types(user)
        self.sees(what, "assword: ")
        self.types(password)

    def log_in(self, what, password):
        self.tries(what, "root", password)
        self.sees(what, "~# ")

    def refuses(self, what, user, password):
        self.tries(what, user, password)
        # After the third time login ends, and the next getty throws away what the port did not send yet: that can be "Login incorrect".
        said = self.sees(what, "Login incorrect|login: |# ")
        if said == "# ":
            fail("%s: %s is in" % (what, user))
        if said != "login: ":
            self.sees(what, "login: ")

    def run(self, command):
        # The end is put together there, so that the typed line does not have it.
        self.types(command + "; echo \"en\"d-of-it")
        return self.sees(command, r"(?s).*?\nend-of-it\n").split("\n", 1)[1]


def boot_files(disk, change):
    """The files of the first partition; `change` gets the lines of uEnv.txt."""
    files = start.fat_files(disk)
    lines = change(files["uEnv.txt"].rstrip(b"\0").splitlines(keepends=True))
    files["uEnv.txt"] = b"".join(lines) + b"\0"
    data, _ = fat16.make(65535, "boot", list(files.items()))
    with open(disk, "r+b") as f:
        f.seek(512)
        f.write(data)


def power(program, disk):
    port = Port(disk)
    usual = list(trial.QEMU)
    trial.QEMU += port.options()
    try:
        device = trial.Device(program, disk, "/dev/null")
    finally:
        trial.QEMU[:] = usual
    port.connect()
    return device, port


def page(device, method, path, body=None, cookie=""):
    begin = time.time()
    while True:
        try:
            status, text, new = start.ask(device.web, method, path, body, cookie)
            if status < 300:
                return new
            fail("%s: %d %s" % (path, status, text))
        except (OSError, http.client.HTTPException) as e:
            if time.time() - begin > 300:
                fail("no page: %s" % e)
            time.sleep(2)


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    program, linux, image, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    begin = last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    card = trial.Card(linux, image, work, "console", "")
    start.without_key(card.disk)
    lines = start.fat_files(image)["uEnv.txt"].rstrip(b"\0").splitlines(keepends=True)
    if sum(line.startswith(OURS) for line in lines) != 2:
        fail("the image does not say which serial port the messages go to")
    boot_files(card.disk, lambda _: lines)
    device, port = power(program, card.disk)
    try:
        port.sees("the first start", "login: ", 400)
        said = port.text()
        if "OpenRC" not in said or device.text().count("OpenRC"):
            fail("the messages of the start are not on UART1: " + said[-1500:])
        for word in "panic", "Oops", "respawning too fast", "can't open", "Welcome to Alpine":
            if word in said:
                fail("on the serial port: " + word)
        for user, password in ("root", ""), ("root", "*"), ("root", "root"), ("gluur-web", ""), ("nobody", ""):
            port.refuses("no password yet", user, password)
        ok("a new card: messages and a login on UART1, and nobody gets in while there is no password")

        cookie = page(device, "POST", "/api/setup", {"name": "owner", "password": FIRST})
        time.sleep(15)
        port.refuses("a wrong password", "root", SECOND)
        port.log_in("the password of the administrator", FIRST)
        who = port.run("id -u; tty; cat /proc/cmdline; cat /sys/class/tty/console/active")
        for word in "0\n/dev/ttyS1\n", " console=ttyS1,115200 ", "\nttyS1\n":
            if word not in who:
                fail("no %r in %r" % (word, who))
        kernel = port.run("dmesg -r")
        for level in range(4, 9):
            size = sum(len(m.group(2)) + 1 for m in re.finditer(r"(?m)^<(\d+)>(.*)$", kernel) if int(m.group(1)) % 8 < level)
            print("    loglevel=%d: Linux writes %d bytes in this start, %.1f s at 115200 baud" % (level, size, size / SPEED), flush=True)
        ok("root logs in with the password of the administrator")

        cookie = page(device, "POST", "/api/login", {"name": "owner", "password": FIRST}) or cookie
        page(device, "POST", "/api/password", {"old": FIRST, "new": SECOND}, cookie)
        port.sees("after a change of the password", "login: ")
        port.refuses("the old password", "root", FIRST)
        tried = time.time()
        for n in range(9):
            port.refuses("wrong password %d" % n, "root", "wrong")
        tried = time.time() - tried
        port.log_in("after wrong passwords", SECOND)
        ok("another password in the page ends the login at once; 9 wrong passwords take %d s, and then the right one works" % tried)

        port.types("reboot")
        port.sees("restart", "Restarting system|login: ", 200)
        port.sees("after a restart", "login: ", 400)
        port.log_in("after a restart", SECOND)
        port.types("sync; exit")
        port.sees("exit", "login: ")
        ok("a restart shows its messages and asks again")
        device.off()

        boot_files(card.disk, lambda old: [line for line in old if not line.startswith(OURS)] + [b"othbootargs=earlycon=sbi loglevel=6\n"])
        device, port = power(program, card.disk)
        port.sees("messages on UART0", "login: ", 400)
        if "OpenRC" in port.text() or "OpenRC" not in device.text():
            fail("the messages are not on UART0")
        port.refuses("messages on UART0", "root", FIRST)
        port.log_in("messages on UART0", SECOND)
        if " console=ttyS0,115200 " not in port.run("cat /proc/cmdline"):
            fail("this start is not the one that was wanted")
        time.sleep(60)
        if "login: " in device.text() or "OpenRC" in port.text():
            fail("the two ports are mixed up")
        ok("a card whose uEnv.txt names UART0 has the login on UART1 too")
    finally:
        device.off()
    print("done in %d s" % (time.time() - begin))


if __name__ == "__main__":
    main()
