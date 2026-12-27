#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""SSH as an owner uses it, on a card without a login key, in QEMU: switched on in the web page, with the password of the first
administrator. Everything from outside, over the web page and SSH with that password.

    images/nanokvm/tests/ssh.py UBOOT KERNEL IMAGE PROGRAMS WORK [OLD OLDPROGRAM]

UBOOT, KERNEL, PROGRAMS and WORK as for update.py. An authorized_keys on the first partition of IMAGE is taken away. OLD is an image in
which root has no password: then this also tests the update from its system to that of IMAGE, and the way back and forth. OLDPROGRAM is
the server of OLD that takes test keys.
"""
import http.client
import json
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import start  # noqa: E402
import trial  # noqa: E402
from trial import fail  # noqa: E402

FIRST, SECOND, THIRD = "correct horse 1: $x\\ \"y\"", "Another-word-2", "Third-word-3"
LIMIT = 900  # seconds until the guard ends a trial: longer than each step here


class Owner:
    """The web page and the SSH port of a device"""

    def __init__(self, program, disk, work):
        self.program, self.disk, self.work = program, disk, work
        self.ask_pass = os.path.join(work, "askpass")
        with open(self.ask_pass, "w") as f:
            f.write("#!/bin/sh\nprintf '%s\\n' \"$THE_PASSWORD\"\n")
        os.chmod(self.ask_pass, 0o755)
        self.password = self.device = None
        self.name = {"name": "owner"}
        self.power()

    def power(self):
        """Pulls the plug and puts it back."""
        if self.device:
            self.device.off()
        self.device = trial.Device(self.program, self.disk, "/dev/null")
        self.cookie = ""

    def starts(self, what, system="a", how="kept", version=None):
        d = self.device
        took = d.starts(what, system, how, page=False)
        begin = time.time()
        while True:
            try:
                if "Completing the start log" in d.text()[d.seen:] and start.ask(d.web, "GET", "/")[0] == 200:
                    break
            except (OSError, http.client.HTTPException):
                pass
            if time.time() - begin > 400 or d.process.poll() is not None:
                fail("%s: no page: %s" % (what, d.text()[-3000:]))
            time.sleep(2)
        if "Read-only file system" in d.text():
            fail(what + ": something wants to write to the system")
        self.cookie = ""
        if self.password:
            self.log_in(what)
            got = self.get("/api/update").get("system")
            if version and got != version:
                fail("%s: system %s runs, not %s" % (what, got, version))
        return took

    def ask(self, method, path, body=None):
        status, text, cookie = start.ask(self.device.web, method, path, body, self.cookie)
        self.cookie = cookie or self.cookie
        return status, text

    def get(self, path):
        status, text = self.ask("GET", path)
        return json.loads(text) if status == 200 else fail("%s: %d %s" % (path, status, text))

    def log_in(self, what):
        status, text = self.ask("POST", "/api/login", dict(self.name, password=self.password))
        if status >= 300:
            fail("%s: the owner cannot log in to the page: %d %s" % (what, status, text))
        time.sleep(3)  # root may get the password now

    def switch(self, on, password=None):
        # The device may take half a minute.
        begin = time.time()
        body = {"on": True, "password": password or self.password} if on else {"on": False}
        try:
            return (*self.ask("POST", "/api/ssh", body), time.time() - begin)
        except TimeoutError:
            fail("the page got no answer about SSH within %d s" % (time.time() - begin))

    def must(self, what, on, **want):
        status, text, took = self.switch(on)
        if status != 200:
            fail("%s: %d %s" % (what, status, text))
        self.is_ssh(what, on=on, works=True, **want)
        return took

    def is_ssh(self, what, **want):
        got = self.get("/api/ssh")
        if any(got.get(k) != v for k, v in want.items()):
            fail("%s: the page says %s, not %s" % (what, got, want))

    def new_password(self, what, new):
        status, text = self.ask("POST", "/api/password", {"old": self.password, "new": new})
        if status >= 300:
            fail("%s: %d %s" % (what, status, text))
        self.password = new
        # Root's one follows a moment later.
        time.sleep(15)

    def command(self, *command):
        return ["ssh", "-F", "none", "-p", str(self.device.port), "-o", "PubkeyAuthentication=no", "-o", "IdentityAgent=none", "-o", "NumberOfPasswordPrompts=1",
                "-o", "ConnectTimeout=20", "-o", "LogLevel=ERROR", "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + self.device.known,
                "root@127.0.0.1", *command]

    def surroundings(self, password):
        return dict(os.environ, SSH_ASKPASS=self.ask_pass, SSH_ASKPASS_REQUIRE="force", DISPLAY="x", THE_PASSWORD=password)

    def ssh(self, what, password, command="echo in", may=True):
        """Logs in as root, or is refused because of the password. All connections come from one address here, so after a wrong password
        this one has to wait, too."""
        begin = time.time()
        while time.time() - begin < 240:
            r = subprocess.run(self.command(command), env=self.surroundings(password), text=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
            if r.returncode == 0:
                return r.stdout if may else fail("%s: this password may not work" % what)
            if "Permission denied" in r.stderr:
                return fail("%s: root cannot log in" % what) if may else None
            if not re.search("reset|closed|Not allowed at this time|timed out", r.stderr):
                fail("%s: %d %s" % (what, r.returncode, r.stdout + r.stderr))
            time.sleep(5)
        fail("%s: no answer: %s" % (what, r.stderr))

    def no_ssh(self, what):
        if start.ssh_answers(self.device.port):
            fail(what + ": SSH answers")

    def session(self, what, password):
        """One that stays open"""
        s = subprocess.Popen(self.command("echo in; exec sleep 100000"), env=self.surroundings(password), text=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return s if s.stdout.readline() == "in\n" else fail(what + ": no session")

    def ends(self, what, session):
        try:
            session.wait(30)
        except subprocess.TimeoutExpired:
            session.kill()
            fail(what + ": an open session stays")

    def restart(self, password):
        self.ssh("restart", password, "sync; (sleep 2; reboot) < /dev/null > /dev/null 2>&1 &")


def new_device(o, ok):
    o.starts("first start")
    o.no_ssh("a new device")
    status, text = o.ask("POST", "/api/setup", {"name": "owner", "password": FIRST})
    if status >= 300:
        fail("setup: %d %s" % (status, text))
    o.password = FIRST
    o.log_in("setup")
    time.sleep(15)
    o.is_ssh("after the setup", possible=True, on=False, root=True, keys=False, works=True)
    o.no_ssh("after the setup")
    status, text, _ = o.switch(True, "wrong")
    if status < 400:
        fail("a wrong password switches SSH on: " + text)
    o.no_ssh("after a wrong password in the page")
    took = o.must("on", True, root=True)
    o.ssh("a wrong password", "wrong", may=False)
    said = o.ssh("the first login", FIRST, """
        p=$(cat /run/gluur-system/sshd.pid); echo "mounts $(readlink /proc/$p/ns/mnt) $(readlink /proc/1/ns/mnt)"
        echo "parent $(awk '/^PPid/ {print $2}' /proc/$p/status)"; echo "shadow $(readlink /etc/shadow) $(stat -Lc '%a %u' /etc/shadow)"
        cat /etc/gluur-system-version""")
    facts = dict(line.split(" ", 1) for line in said.splitlines() if " " in line)
    if len(set(facts["mounts"].split())) != 1 or facts["parent"] != "1" or facts["shadow"] != "../run/gluur-shadow 640 0":
        fail("sshd in the system: %s" % facts)
    ok("a new device has no SSH; the owner switches it on in the page (%d s), and logs in as root with that password; others are refused" % took)

    s = o.session("before the change", FIRST)
    o.new_password("another password", SECOND)
    o.ends("another password", s)
    o.ssh("the old password", FIRST, may=False)
    o.ssh("the new password", SECOND)
    ok("another password in the page: the open session ends, the old one is refused, the new one works")

    s = o.session("restart of the server", SECOND)
    o.ssh("restart of the server", SECOND, "rc-service gluur restart > /dev/null 2>&1")
    time.sleep(40)
    if s.poll() is not None:
        fail("a restart of the server ends an SSH session")
    s.kill()
    o.ssh("after a restart of the server", SECOND)
    ok("a restart of the server leaves sshd and open sessions alone")

    o.restart(SECOND)
    o.starts("restart")
    o.is_ssh("after a restart", on=True, root=True, works=True)
    o.ssh("the old password after a restart", FIRST, may=False)
    o.ssh("after a restart", SECOND)
    o.new_password("before the plug", THIRD)
    o.power()
    o.starts("after the plug")
    o.ssh("the old password after the plug", SECOND, may=False)
    o.ssh("after the plug", THIRD)
    ok("after a restart, and after pulling the plug, SSH is on with the last password")

    # The words are put together there: this command is in the list of programs too.
    said = o.ssh("secrets", THIRD, """f=/var/lib/gluur/state/system/root-password; h=$(cut -c 19- $f); w=-word; c=correct
        { logread; cat /var/lib/gluur/log/*; cat /proc/[0-9]*/cmdline; } 2> /dev/null > /tmp/all
        grep -cF -e "$h" -e "$c horse" -e "Another$w" -e "Third$w" /tmp/all; stat -c '%a %u' $f; logread | grep -c 'gluur: root: has'; rm /tmp/all""")
    if said.split()[:3] != ["0", "600", "0"] or said.split()[3] == "0":
        fail("a secret in the logs or the list of programs, or the log says nothing: %s" % said)
    s = o.session("before off", THIRD)
    o.must("off", False)
    o.ends("off", s)
    o.no_ssh("off")
    o.power()
    o.starts("off, and a start")
    o.is_ssh("off, and a start", on=False, root=True, works=True)
    o.no_ssh("off, and a start")
    o.must("on again", True)
    o.ssh("on again", THIRD)
    ok("no secret in the logs; off ends the open session at once and stays after a start; on again works")


GLUUR = 65536 * 512  # where the volume for settings begins


def put(disk, name, data):
    subprocess.run(["mcopy", "-o", "-i", "%s@@%d" % (disk, GLUUR), "-", "::" + name], input=data, check=True)


def left(disk):
    names = subprocess.run(["mdir", "-b", "-i", "%s@@%d" % (disk, GLUUR), "::"], check=True, stdout=subprocess.PIPE, text=True).stdout
    return {n.split("/")[-1].lower() for n in names.split()}


def key_from_the_volume(o, work, ok):
    """The way in for help: the owner puts a public key on GLUUR of a card that has run already."""
    key = os.path.join(work, "help")
    for f in key, key + ".pub":
        if os.path.exists(f):
            os.remove(f)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "help", "-f", key], check=True)
    with open(key + ".pub", "rb") as f:
        public = f.read()

    def with_key(what, may):
        r = subprocess.run(["ssh", "-F", "none", "-i", key, "-o", "IdentitiesOnly=yes", "-o", "PasswordAuthentication=no", *o.command("echo in")[3:5],
                            "-o", "IdentityAgent=none", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "StrictHostKeyChecking=no",
                            "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1", "echo in"], text=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        if (r.stdout == "in\n") != may:
            fail("%s: the key %s: %s" % (what, "does not work" if may else "works", r.stderr))

    def again(what, **files):
        """The card goes to another computer, gets files, and comes back."""
        time.sleep(5)  # what the page has just stored
        o.device.off()
        for name, data in files.items():
            put(o.disk, name.replace("__", "."), data)
        o.device = None
        o.power()
        o.starts(what)
        if {n.replace("__", ".").lower() for n in files} & left(o.disk):
            fail("%s: still on the card: %s" % (what, left(o.disk)))

    o.starts("a new device")
    status, text = o.ask("POST", "/api/setup", {"name": "owner", "password": FIRST})
    if status >= 300:
        fail("setup: %d %s" % (status, text))
    o.password = FIRST
    o.log_in("setup")
    o.no_ssh("no key yet")
    again("a key on the volume", authorized_keys=public)
    with_key("a key on the volume", True)
    o.is_ssh("a key on the volume", on=True, keys=True)
    o.must("off in the page", False)
    again("the key again, after off", authorized_keys=public)
    o.no_ssh("the key again, after off")
    o.is_ssh("the key again, after off", on=False)
    again("with [ssh]", authorized_keys=public, gluur__toml=b"[ssh]\r\nenabled = true\r\n")
    with_key("with [ssh]", True)
    o.is_ssh("with [ssh]", on=True, keys=True)
    ok("a public key on the volume GLUUR opens SSH on a device in use; after off in the page it also takes [ssh] in gluur.toml")


class Kit:
    """Cards with a server that takes test keys, and signed files of systems. PROGRAMS as for update.py"""

    def __init__(self, linux, programs, work):
        self.linux, self.programs, self.work = linux, programs, work
        os.makedirs(work, exist_ok=True)
        for name in "test.key", "test.key.pub":
            if os.path.exists(os.path.join(work, name)):
                os.remove(os.path.join(work, name))
        self.call("gluur-sign", "test-key", "test.key")
        key = re.search("(?m)^[0-9a-f]{194}$", self.call("gluur-sign", "public", "test.key.pub")).group()
        self.options = "gluur_options=\"--update-key %s --trial-time %d\"" % (key, LIMIT - 100)

    def call(self, name, *words, fails=False):
        r = subprocess.run([os.path.join(self.programs, name), *words], cwd=self.work, text=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=600)
        return r.stdout if bool(r.returncode) == fails else fail("%s %s: %d %s" % (name, " ".join(words[:2]), r.returncode, r.stdout))

    def card(self, image, name, version, server=None):
        """A card without a login key"""
        c = trial.Card(self.linux, image, self.work, name, "gluur.limit=%d" % LIMIT)
        start.without_key(c.disk)
        with open(server or os.path.join(self.programs, "gluur"), "rb") as f:
            c.files["/usr/bin/gluur"] = c.files["/usr/bin/gluur"][0], f.read()
        settings, count = re.subn(rb"(?m)^gluur_options=.*$", self.options.encode(), c.files["/etc/conf.d/gluur"][1])
        if count != 1:
            fail("no gluur_options in /etc/conf.d/gluur")
        c.files["/etc/conf.d/gluur"] = c.files["/etc/conf.d/gluur"][0], settings
        c.place(common.SYSTEM, c.make(version))
        return c

    def pack(self, card, version, board, file):
        """The signed file with the system of a card"""
        for name, data in ("kernel", card.kernel), ("system", card.make(version)):
            with open(os.path.join(self.work, name), "wb") as f:
                f.write(data)
        # 9.0.0 is the server in it: newer than what runs, or it would be refused.
        self.call("gluur-sign", "test-pack", "test.key", "--system", version, "9.0.0", board, file, "kernel", "system")

    def peep(self, o, *words, fails=False):
        """Does something in the page of a device, with the password of the owner."""
        with open(os.path.join(self.work, "gluur-peep.password"), "w") as f:
            f.write(o.password)
        return self.call("gluur-peep", "127.0.0.1:%d" % o.device.web, *words, fails=fails)

    def visit(self, o, what, *want):
        """A person opens the page, so the trial of this system ends well."""
        self.peep(o, "visit", o.get("/api/update")["version"])
        time.sleep(8)
        o.device.is_mark(what, *want)


def main():
    if len(sys.argv) not in (6, 8):
        sys.exit(__doc__)
    program, linux, image, programs, work, *old = map(os.path.abspath, sys.argv[1:])
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    kit = Kit(linux, programs, work)
    new = kit.card(image, "ssh", "2.0.0")
    o = Owner(program, new.disk, work)
    try:
        new_device(o, ok)
    finally:
        o.device.off()
    os.remove(new.disk)
    used = kit.card(image, "key", "2.0.0")
    o = Owner(program, used.disk, work)
    try:
        key_from_the_volume(o, work, ok)
    finally:
        o.device.off()
    os.remove(used.disk)
    if not old:
        return

    before = kit.card(old[0], "back", "1.0.0", old[1])
    kit.pack(new, "2.0.0", "nanokvm-cube", "new.update")
    o = Owner(program, before.disk, work)

    def other_system(what):
        """The button in the page that goes to the other system"""
        status, text = o.ask("POST", "/api/update/back", {"system": True, "password": o.password})
        if status != 200:
            fail("%s: %d %s" % (what, status, text))

    try:
        o.starts("the old system")
        o.name = {}  # as gluur-peep does it
        o.ask("POST", "/api/setup", {"password": FIRST})
        o.password = FIRST
        o.log_in("the old system")
        o.no_ssh("the old system")
        if o.ask("GET", "/api/ssh")[0] == 200:
            fail("OLD has SSH in the page")
        kit.peep(o, "update", "new.update")
        o.starts("the update", "b", "trial", "2.0.0")
        o.no_ssh("after the update")
        o.is_ssh("after the update", on=False, root=True, works=True)
        kit.visit(o, "after the update", "b", False)
        o.must("on after the update", True, root=True)
        o.ssh("on after the update", FIRST)
        ok("an update from a system without this: SSH stays off, root gets the password at the first login to the page, and SSH can be switched on")

        other_system("back to the old system")
        o.starts("back in the old system", "a", "trial", "1.0.0")
        kit.visit(o, "back in the old system", "a", False)
        o.no_ssh("back in the old system")
        log = common.start_logs(before.disk)[-1]
        if "There is no key for SSH" not in log or "gluur.system=a" not in log:
            fail("the old system does not say why SSH is off: " + log[-3000:])
        o.new_password("in the old system", SECOND)
        o.power()
        o.starts("a start of the old system", version="1.0.0")
        o.no_ssh("a start of the old system")
        ok("back in the old system: the page works, SSH is off, and the start log says that there is no key")

        other_system("the new system again")
        o.password = None  # nobody logs in yet
        o.starts("the new system again", "b", "trial")
        time.sleep(20)
        o.no_ssh("the new system again, before a login to the page")
        o.password = SECOND
        o.log_in("the new system again")
        time.sleep(15)
        kit.visit(o, "the new system again", "b", False)
        o.is_ssh("the new system again", on=False, root=True, works=True)
        o.must("on in the new system again", True)
        o.ssh("the password from before", FIRST, may=False)
        o.ssh("the password of now", SECOND)
        ok("in the new system again, after another password in the old one: the password from before does not work, and SSH is off until it is switched on")
    finally:
        o.device.off()


if __name__ == "__main__":
    main()
