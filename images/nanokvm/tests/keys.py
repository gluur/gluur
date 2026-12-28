#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Keys for SSH that an owner adds and removes in the web page, with the sshd of the image, in QEMU: what the page says is what counts.

    images/nanokvm/tests/keys.py UBOOT KERNEL IMAGE PROGRAMS WORK [OLD OLDPROGRAM]

As for ssh.py. OLD is an image whose system keeps a second list of keys on the card, such as 0.1.0-rc.4: then this also tests the update
from its system. PARTS="new removed" runs only these parts; without it all run: new, removed, alone, damaged, boot and, with OLD, update.
"""
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import ssh  # noqa: E402
from trial import fail  # noqa: E402

PASSWORD = ssh.FIRST
PAGE = "/var/lib/gluur/state/system/authorized_keys"
SECOND_LIST = "/var/lib/gluur/ssh/authorized_keys"


class Owner(ssh.Owner):
    def key(self, name):
        """A new key; returns its public half."""
        file = os.path.join(self.work, name)
        for f in file, file + ".pub":
            if os.path.exists(f):
                os.remove(f)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", file], check=True)
        with open(file + ".pub") as f:
            return f.read()

    def key_command(self, name, *command):
        return ["ssh", "-F", "none", "-p", str(self.device.port), "-i", os.path.join(self.work, name), "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                "-o", "PreferredAuthentications=publickey", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "LogLevel=ERROR",
                "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1", *command]

    def with_key(self, what, name, may):
        """Logs in with this key, or is refused because of it. After a refusal the address has to wait, as in ssh.py."""
        begin = time.time()
        while time.time() - begin < 240:
            r = subprocess.run(self.key_command(name, "echo in"), text=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
            if r.returncode == 0:
                return None if may else fail("%s: the key %s works" % (what, name))
            if "Permission denied" in r.stderr:
                return fail("%s: the key %s does not work" % (what, name)) if may else None
            if not re.search("reset|closed|Not allowed at this time|timed out", r.stderr):
                fail("%s: %d %s" % (what, r.returncode, r.stdout + r.stderr))
            time.sleep(5)
        fail("%s: no answer: %s" % (what, r.stderr))

    def key_session(self, what, name):
        s = subprocess.Popen(self.key_command(name, "echo in; exec sleep 100000"), text=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL)
        return s if s.stdout.readline() == "in\n" else fail(what + ": no session")

    def stays(self, what, session):
        time.sleep(3)
        if session.poll() is not None:
            fail(what + ": an open session ends")

    def add(self, what, name):
        status, text = self.ask("POST", "/api/ssh/keys", {"text": self.key(name), "password": self.password})
        if status != 200:
            fail("%s: adding %s: %d %s" % (what, name, status, text))

    def remove(self, what, name):
        r = subprocess.run(["ssh-keygen", "-l", "-f", os.path.join(self.work, name + ".pub")], check=True, text=True, stdout=subprocess.PIPE)
        status, text = self.ask("POST", "/api/ssh/keys/remove", {"print": r.stdout.split()[1], "password": self.password})
        if status != 200:
            fail("%s: removing %s: %d %s" % (what, name, status, text))

    def listed(self, what, *names, **want):
        got = self.get("/api/ssh")
        if [k["name"] for k in got["list"]] != list(names):
            fail("%s: the page lists %s, not %s" % (what, got["list"], names))
        self.is_ssh(what, works=True, **want)

    def begins(self):
        """A device with an owner and SSH"""
        self.starts("a new device")
        status, text = self.ask("POST", "/api/setup", dict(self.name, password=PASSWORD))
        if status >= 300:
            fail("setup: %d %s" % (status, text))
        self.password = PASSWORD
        self.log_in("setup")
        time.sleep(15)
        self.must("on", True, root=True)

    def again(self, what):
        self.restart(PASSWORD)
        self.starts(what)

    def root(self, what, command):
        return self.ssh(what, PASSWORD, command)


def new(o, ok):
    o.begins()
    o.add("a new key", "one")
    o.with_key("a new key, without a restart", "one", True)
    s = o.key_session("a new key", "one")
    o.add("one more", "two")
    o.with_key("one more", "two", True)
    o.stays("one more key", s)
    s.kill()
    o.listed("two keys", "one", "two", on=True)
    ok("a key from the page works without a restart, and a new one leaves open sessions alone")


def removed(o, ok):
    o.begins()
    o.add("keys", "one")
    o.add("keys", "two")
    # So that each system has them in force.
    o.again("a restart with two keys")
    o.with_key("two keys", "one", True)
    s = o.key_session("two keys", "one")
    o.remove("a removed key", "one")
    o.with_key("a removed key", "one", False)
    o.with_key("the other key", "two", True)
    o.stays("a removed key", s)
    s.kill()
    ok("a removed key is refused at once, and its open session goes on; the other key works")

    s = o.key_session("the last key", "two")
    o.remove("the last key", "two")
    o.with_key("the last key", "two", False)
    o.stays("the last key", s)
    s.kill()
    o.listed("no key", on=True, keys=False)
    o.again("a restart without a key")
    for name in "one", "two":
        o.with_key("after a restart", name, False)
    o.must("off", False)
    o.no_ssh("off")
    o.must("on again", True)
    for name in "one", "two":
        o.with_key("after off and on", name, False)
    o.root("the password", "true")
    ok("the last key is refused at once, after a restart, and after SSH was off and on; the password works")


def alone(o, ok):
    """Root has no password, because the first administrator is gone: a key is the only way in."""
    o.begins()
    owner, = o.get("/api/users")
    status, text = o.ask("POST", "/api/users", {"name": "other", "rights": owner["rights"], "secret": ssh.SECOND, "password": PASSWORD})
    if status != 200:
        fail("the other administrator: %d %s" % (status, text))
    o.add("a key", "one")
    o.name, o.password = {"name": "other"}, ssh.SECOND
    o.log_in("the other administrator")
    status, text = o.ask("DELETE", "/api/users/" + owner["id"], {"password": o.password})
    if status != 200:
        fail("the first administrator goes: %d %s" % (status, text))
    time.sleep(15)
    o.listed("without a password", "one", on=True, root=False)
    o.with_key("without a password", "one", True)
    s = o.key_session("without a password", "one")
    o.remove("the only way in", "one")
    o.ends("the only way in", s)
    o.no_ssh("the only way in")
    o.listed("the only way in", on=False, root=False)
    status, text, _ = o.switch(True)
    if status < 400:
        fail("SSH can be switched on with no key and no password: " + text)
    o.add("a new only way in", "two")
    o.no_ssh("a key alone switches nothing on")
    o.must("on with a key", True, root=False)
    o.with_key("on with a key", "two", True)
    o.with_key("on with a key", "one", False)
    ok("without a password of root, SSH goes off with the last key and open sessions end; with a new key it can be switched on, without a restart")


def damaged(o, ok):
    o.begins()
    o.add("a key", "one")
    o.again("a restart with a key")
    o.with_key("a key", "one", True)
    o.root("a damaged list", "echo nonsense >> %s; /usr/lib/gluur/system-changed" % PAGE)
    o.with_key("a damaged list", "one", False)
    o.again("a restart with a damaged list")
    o.listed("a damaged list", on=True, damaged=True)
    o.with_key("a damaged list after a restart", "one", False)
    o.add("after the damage", "two")
    o.with_key("after the damage", "two", True)
    o.with_key("after the damage", "one", False)
    o.listed("after the damage", "two", on=True, damaged=False)
    ok("no key of a damaged list works, also after a restart; SSH with the password stays, and the next key repairs the list")


def boot(o, ok):
    o.begins()
    o.root("a key in /boot", "mount -o remount,rw /boot && printf '%%s\\r\\n' '%s' > /boot/authorized_keys; mount -o remount,ro /boot" % o.key("card").strip())
    o.add("a key in /boot", "one")
    o.again("a restart with a key in /boot")
    for name in "card", "one":
        o.with_key("a key in /boot", name, True)
    o.listed("a key in /boot", "one", builtIn=True)
    o.remove("the key of the page", "one")
    o.with_key("the key of the page", "one", False)
    o.with_key("the key in /boot stays", "card", True)
    o.again("a restart with only the key in /boot")
    o.with_key("only the key in /boot", "card", True)
    o.with_key("only the key in /boot", "one", False)
    ok("a key in /boot works and stays when the last one of the page goes")


def update(o, ok, kit):
    o.begins()
    for name in "removed", "stays":
        o.add("the old system", name)
    o.again("a restart of the old system")
    o.remove("the old system", "removed")
    o.root("a key by hand", "echo '%s' >> %s; sync" % (o.key("hand").strip(), SECOND_LIST))
    for name in "removed", "hand", "stays":
        o.with_key("the old system has a second list", name, True)
    kit.peep(o, "update", "new.update")
    o.starts("the update", "b", "trial", "2.0.0")
    for name in "removed", "hand":
        o.with_key("after the update", name, False)
    o.with_key("after the update", "stays", True)
    if o.root("the second list", "ls %s* 2> /dev/null || :" % SECOND_LIST).strip():
        fail("after the update: the second list is still there")
    kit.visit(o, "after the update", "b", False)
    ok("after an update, the removed key and one added by hand to the second list do not work, and the key in the page does")

    status, text = o.ask("POST", "/api/update/back", {"system": True, "password": o.password})
    if status != 200:
        fail("back: %d %s" % (status, text))
    o.starts("back in the old system", "a", "trial", "1.0.0")
    for name in "removed", "hand":
        o.with_key("back in the old system", name, False)
    o.with_key("back in the old system", "stays", True)
    ok("back in the old system they do not work either")


def main():
    if len(sys.argv) not in (6, 8):
        sys.exit(__doc__)
    program, linux, image, programs, work, *old = map(os.path.abspath, sys.argv[1:])
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    parts = {"new": new, "removed": removed, "alone": alone, "damaged": damaged, "boot": boot}
    chosen = os.environ.get("PARTS", " ".join(parts) + (" update" if old else "")).split()
    if not chosen or set(chosen) - set(parts) - ({"update"} if old else set()):
        sys.exit(__doc__)
    kit = ssh.Kit(linux, programs, work)
    for name in chosen:
        if name == "update":
            target = kit.card(image, "target", "2.0.0")
            kit.pack(target, "2.0.0", "nanokvm-cube", "new.update")
            os.remove(target.disk)
            card, more = kit.card(old[0], name, "1.0.0", old[1]), (kit,)
        else:
            card, more = kit.card(image, name, "2.0.0"), ()
        o = Owner(program, card.disk, work)
        try:
            {**parts, "update": update}[name](o, ok, *more)
        finally:
            o.device.off()
        os.remove(card.disk)


if __name__ == "__main__":
    main()
