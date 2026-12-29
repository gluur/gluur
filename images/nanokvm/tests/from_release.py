#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The update from an older version over the web page, and the way back, in QEMU from U-Boot on.

    images/nanokvm/tests/from_release.py UBOOT KERNEL IMAGE PROGRAMS OLD OLDPROGRAM WORK

UBOOT, KERNEL, PROGRAMS and WORK as for update.py. IMAGE is the new version. OLD is the image of the older one, and OLDPROGRAM is its server
that takes test keys. An authorized_keys on the first partition is taken away.
"""
import json
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import fat16  # noqa: E402
import ssh  # noqa: E402
from trial import fail  # noqa: E402

NAME = "den-pc"  # from gluur.toml on the card of the old version
PORT_80 = "(printf 'GET / HTTP/1.1\\r\\nHost: gluur.local\\r\\n\\r\\n'; sleep 2) | nc -w 5 127.0.0.1 80 | head -n 1; true"


def main():
    if len(sys.argv) != 8:
        sys.exit(__doc__)
    program, linux, image, programs, old, old_program, work = map(os.path.abspath, sys.argv[1:])
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    def version(path):
        return common.system(path)["/etc/gluur-system-version"][1].decode().strip()

    before, after = version(old), version(image)
    kit = ssh.Kit(linux, programs, work)
    new = kit.card(image, "new", after)
    kit.pack(new, after, "nanokvm-cube", "new.update")
    os.remove(new.disk)
    card = kit.card(old, "old", before, old_program)
    size = common.MARK - common.SETTINGS
    files = {**fat16.read(card.bytes(common.SETTINGS, size)), "gluur.toml": b"[device]\nhostname = \"%s\"\n" % NAME.encode()}
    card.place(common.SETTINGS, fat16.make(size // 512, "GLUUR", list(files.items()))[0])
    o = ssh.Owner(program, card.disk, work)

    def stays(what, name):
        """Before anybody logs in"""
        end = time.time() + 60
        while o.device.mark() != (name, False):
            if time.time() > end:
                fail("%s: the server runs, but the mark says %s" % (what, o.device.mark()))
            time.sleep(1)

    def is_same(what):
        """The user, SSH with the password, and the files are those from before the first update."""
        o.password = ssh.FIRST
        o.log_in(what)
        o.is_ssh(what, on=True, root=True, works=True)
        said = o.ssh(what, ssh.FIRST, "cat /data/file; hostname; " + PORT_80).splitlines()
        if said[:2] != ["kept", NAME]:
            fail("%s: /data and the name: %s" % (what, said))
        return said[2:]

    def update(what):
        kit.peep(o, "update", "new.update")
        o.password = None  # nobody logs in
        o.starts(what, "b", "trial")
        stays(what, "b")
        if not is_same(what)[0].startswith("HTTP/1.1 307 "):
            fail(what + ": port 80 does not lead to the page")
        got = o.get("/api/update")
        if got["system"] != after:
            fail("%s: %s" % (what, got))
        end = time.time() + 60
        while not (got := o.get("/api/hostname")).get("settled") and time.time() < end:
            time.sleep(2)
        if (got["name"], got["used"], got["settled"]) != (NAME, NAME + ".local", True):
            fail("%s: the name in the page: %s" % (what, got))

    try:
        o.starts(before)
        status, text = o.ask("POST", "/api/setup", {"name": "admin", "password": ssh.FIRST})
        if status >= 300:
            fail("setup: %d %s" % (status, text))
        o.name, o.password = {"name": "admin"}, ssh.FIRST
        o.log_in("setup")
        time.sleep(15)
        o.must("SSH", True, root=True)
        o.ssh("a file", ssh.FIRST, "echo kept > /data/file; sync")
        update("the update")
        ok("%s takes %s over the page; it stays without a login, with the same user, password, name, SSH and files, and port 80 leads to the page" % (before, after))

        o.power()
        o.starts("after the plug", "b", "kept", after)
        status, text = o.ask("POST", "/api/update/back", {"system": True, "password": ssh.FIRST})
        if status != 200:
            fail("back: %d %s" % (status, text))
        o.password = None
        o.starts("back", "a", "trial")
        time.sleep(30)
        # 0.1.0-rc.2 and older only stay after a login.
        asks = before.endswith(("-rc.1", "-rc.2"))
        if o.device.mark() != ("b" if asks else "a", False):
            fail("back to %s: the mark is %s before somebody logs in" % (before, o.device.mark()))
        is_same("back")
        kit.visit(o, "back, after a login", "a", False)
        o.power()
        o.starts("back, after the plug", "a", "kept", before)
        ok("back to %s over the page: it stays %s" % (before, "after a login" if asks else "without a login"))

        update("the update again")
        ok("the same update again: %s" % json.dumps({k: v for k, v in o.get("/api/update").items() if k in ("system", "system_failed")}))
    finally:
        o.device.off()


if __name__ == "__main__":
    main()
