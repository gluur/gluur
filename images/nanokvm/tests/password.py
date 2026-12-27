#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Root gets the password of the first administrator each time, in QEMU, while somebody else connects to SSH again and again.

    images/nanokvm/tests/password.py UBOOT KERNEL IMAGE KEY WORK

As for trial.py. ROUNDS in the environment: how often for each case, 100 without it. SSH is on because of the key, so sshd has to start again
when root gets a password and had none. A change from one to another leaves sshd alone.
"""
import os
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import ssh  # noqa: E402
import trial  # noqa: E402
from trial import fail  # noqa: E402

LOST = "root did not get the new password"


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    rounds = int(os.environ.get("ROUNDS", "100"))
    card = trial.Card(linux, image, work, "password", "gluur.limit=900")
    o = ssh.Owner(program, card.disk, work)
    o.device.key = key
    quiet, tries = threading.Event(), [0]

    def somebody():
        while not quiet.wait(1.3):
            subprocess.run(["ssh", "-F", "none", "-p", str(o.device.port), "-o", "BatchMode=yes", "-o", "PubkeyAuthentication=no", "-o", "ConnectTimeout=5",
                            "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1", "true"],
                           stdin=subprocess.DEVNULL, capture_output=True)
            tries[0] += 1

    def inside(command, limit=120):
        """With the key. A login while sshd starts again fails, so more than once."""
        end = time.time() + limit
        while (said := o.device.run(command + "\necho the-end", check=False)) is None or "the-end" not in said:
            if time.time() > end:
                fail("no login with the key")
            time.sleep(2)
        return said.replace("the-end\n", "")

    def root_is(what, has, limit=90):
        end = time.time() + limit
        while (got := o.get("/api/ssh"))["root"] != has:
            if time.time() > end:
                fail("%s: the page says %s\n%s" % (what, got, inside("logread | tail -n 25")))
            time.sleep(0.3)
        return got

    def nobody(then=":"):
        """As before the first administrator. The command runs when SSH has settled."""
        inside("""rc-service gluur stop > /dev/null 2>&1; rm -f /var/lib/gluur/state/web/auth.toml /var/lib/gluur/state/system/root-password
            /usr/lib/gluur/system-changed; rc-service gluur start > /dev/null 2>&1
            """ + then)
        o.cookie = ""
        for _ in range(120):
            try:
                if o.get("/api/state")["setup"]:
                    return
            except (OSError, ssh.http.client.HTTPException):
                pass
            time.sleep(0.5)
        fail("the page does not ask for the first administrator")

    try:
        o.starts("start")
        other = threading.Thread(target=somebody, daemon=True)
        other.start()

        for i in range(1, rounds + 1):
            what = "first administrator, %d" % i
            if i > 1:
                nobody()
            status, text = o.ask("POST", "/api/setup", {"name": "owner", "password": ssh.FIRST})
            if status >= 300:
                fail("%s: %d %s" % (what, status, text))
            root_is(what, True)
        if LOST in inside("logread"):
            fail("first administrator: the log says: " + LOST)
        print("ok: root got the password of a new first administrator %d times" % rounds, flush=True)

        o.password = ssh.FIRST
        for i in range(1, rounds + 1):
            new = "The-password-%d" % i
            status, text = o.ask("POST", "/api/password", {"old": o.password, "new": new})
            if status >= 300:
                fail("changed password, %d: %d %s" % (i, status, text))
            o.password = new
            # The page says "yes" for the old one for a moment. The system has the new one when its log says so once more.
            time.sleep(2)
            root_is("changed password, %d" % i, True)
            if i % 10 == 0:
                time.sleep(5)
                if LOST in inside("logread"):
                    fail("changed password, %d: the log says: %s" % (i, LOST))
        quiet.set()
        other.join()
        time.sleep(20)
        root_is("the last password", True)
        o.ssh("the last password", o.password)
        o.ssh("the one before", "The-password-%d" % (rounds - 1), may=False)
        print("ok: root got a changed password %d times; the last one works, the one before does not. Somebody else connected %d times" % (rounds, tries[0]), flush=True)

        # sshd does not start: root has no password then, and the log and the page say so.
        time.sleep(60)  # after a wrong password this address has to wait
        nobody("printf '#!/bin/sh\\nexit 1\\n' > /tmp/none; chmod 755 /tmp/none; mount --bind /tmp/none /usr/sbin/sshd; "
               "(sleep 90; umount /usr/sbin/sshd) < /dev/null > /dev/null 2>&1 &")
        before, new = o.password, "The-password-after"
        status, text = o.ask("POST", "/api/setup", {"name": "owner", "password": new})
        if status >= 300:
            fail("without sshd: %d %s" % (status, text))
        o.password = new
        time.sleep(20)
        said = root_is("without sshd", False, 40)
        time.sleep(100)
        o.log_in("after that")
        root_is("the next login", True)
        time.sleep(5)
        o.ssh("the next login", new)
        o.ssh("the old one", before, may=False)
        log = o.ssh("the log", new, "logread", may=True)
        if "sshd does not start again" not in log or LOST not in log:
            fail("without sshd: not in the log: %s" % log[-3000:])
        print("ok: when sshd does not start, root has no password, and the log and the page say so (%s); the next login to the page repairs it" % said, flush=True)
    finally:
        quiet.set()
        o.device.off()


if __name__ == "__main__":
    main()
