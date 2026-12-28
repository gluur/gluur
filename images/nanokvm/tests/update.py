#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Updates of the whole system over the web page, with U-Boot, the layout, the read-only system and the server, in QEMU.

    images/nanokvm/tests/update.py UBOOT KERNEL IMAGE KEY PROGRAMS WORK

UBOOT, KERNEL, IMAGE and KEY as for trial.py. PROGRAMS is a folder with three programs of the `server` repository, made by its
tools/build.sh: `gluur` from out/test/riscv64, the only one that takes test keys, and `gluur-peep` and `gluur-sign` from out/x86_64 for
this computer. CUTS=N cuts the power at N moments of an update, 6 without it.

The key for the signature is made here. A cut stops QEMU: what the system has written by then is on the card, in that order. A real card
can lose or mix up the last sectors.
"""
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
import trial  # noqa: E402
from trial import fail  # noqa: E402

LIMIT, READY = 320, 170  # seconds until the guard ends a trial, and until the server does


def main():
    if len(sys.argv) != 7:
        sys.exit(__doc__)
    program, linux, image, key, programs, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    sign, peep = (os.path.join(programs, n) for n in ("gluur-sign", "gluur-peep"))

    def call(*command, check=True):
        r = subprocess.run(command, cwd=work, text=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        if check and r.returncode:
            fail("%s: %s" % (" ".join(command[:3]), r.stdout))
        return r.stdout
    for name in "test.key", "test.key.pub", "gluur-peep.password":
        if os.path.exists(os.path.join(work, name)):
            os.remove(os.path.join(work, name))
    call(sign, "test-key", "test.key")
    card = trial.Card(linux, image, work, "update", "gluur.limit=%d" % LIMIT)
    with open(os.path.join(programs, "gluur"), "rb") as f:
        card.files["/usr/bin/gluur"] = card.files["/usr/bin/gluur"][0], f.read()
    options = "gluur_options=\"--update-key %s --trial-time %d\"" % (re.search("(?m)^[0-9a-f]{194}$", call(sign, "public", "test.key.pub")).group(), READY)
    settings, count = re.subn(rb"(?m)^gluur_options=.*$", options.encode(), card.files["/etc/conf.d/gluur"][1])
    if count != 1:
        fail("no gluur_options in /etc/conf.d/gluur")
    card.files["/etc/conf.d/gluur"] = card.files["/etc/conf.d/gluur"][0], settings
    card.place(common.SYSTEM, card.make("1.0.0"))
    parts = {}

    def update(version, change=None):
        """The signed file of an update"""
        parts[version] = card.make(version, change)
        for name, data in ("kernel", card.kernel), ("system", parts[version]):
            with open(os.path.join(work, name), "wb") as f:
                f.write(data)
        # 9.0.0 is the server in it: newer than what runs, or it would be refused.
        call(sign, "test-pack", "test.key", "--system", version, "9.0.0", "nanokvm-cube", version + ".update", "kernel", "system")
        return version + ".update"

    device = trial.Device(program, card.disk, key)
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    def here():
        return "127.0.0.1:%d" % device.web

    def state():
        text = call(peep, here(), "api", "GET", "/api/update")
        return json.loads(text[text.index("{"):text.rindex("}") + 1])

    def is_state(what, **want):
        got = state()
        if any(got.get(k) != v for k, v in want.items()):
            fail("%s: %s" % (what, got))

    def visit():
        call(peep, here(), "visit", state()["version"])

    def stays(what, name):
        end = time.time() + 60
        while device.mark() != (name, False):
            if time.time() > end:
                fail("%s: the server runs, but the mark says %s" % (what, device.mark()))
            time.sleep(1)

    def install(file):
        said = call(peep, here(), "update", file)
        if "the device took" not in said:
            fail("update: " + said)

    def written(version, name):
        kernel, system = (common.KERNEL, common.SYSTEM) if name == "a" else (common.KERNEL_B, common.SYSTEM_B)
        if card.bytes(kernel, len(card.kernel)) != card.kernel or card.bytes(system, len(parts[version])) != parts[version]:
            fail("system %s is not what the update %s had" % (name, version))

    def in_order(what):
        if "Requesting system reboot" not in device.end:
            fail("%s: the restart was not in order: %s" % (what, device.end[-3000:]))

    try:
        device.starts("first start", "a", "kept", version="1.0.0")
        is_state("first start", system="1.0.0", new=False)
        install(update("1.1.0"))
        device.starts("the update", "b", "trial", version="1.1.0")
        in_order("the update")
        written("1.1.0", "b")
        stays("the update", "b")  # before anybody logs in
        is_state("the trial", system="1.1.0", new=True)
        device.quiet("the trial stays", LIMIT + 60)
        device.restart()
        device.starts("after a restart", "b", "kept", version="1.1.0")
        is_state("after a restart", system="1.1.0", new=False)
        ok("a whole update over the web page: its server starts, and it stays without a login")

        # Another program has the port of the page, from before the server starts.
        path = "/usr/lib/gluur/server-prepare"
        before, rest = card.files[path][1].split(b"\n", 1)
        taken = b"\n(while :; do nc -l -p 443; done) < /dev/null > /dev/null 2>&1 &\nsleep 1\n"
        install(update("1.2.0", {path: before + taken + rest}))
        device.starts("no page", "a", "trial", page="ssh", version="1.2.0")
        written("1.2.0", "a")
        took = device.starts("no page, back", "b", "kept", LIMIT + 200, version="1.1.0")
        in_order("no page")
        is_state("no page, back", system="1.1.0", system_failed="1.2.0")
        ok("the server of the update cannot open its port: back after %d s, and the page says so: %s" % (took, state()["why"]))

        install(update("1.3.0", {"/usr/bin/gluur": b"#!/bin/sh\nexit 1\n"}))
        device.starts("no server", "a", "trial", page="ssh", version="1.3.0")
        took = device.starts("no server, back", "b", "kept", LIMIT + 200, version="1.1.0")
        in_order("no server")
        ok("the server of the update never runs: the guard goes back after %d s" % took)

        install(update("1.4.0"))
        device.starts("another good one", "a", "trial", version="1.4.0")
        stays("another good one", "a")
        good = card.bytes(common.KERNEL + (5 << 20), 1)
        device.run("(sleep 2; poweroff) < /dev/null > /dev/null 2>&1 &")
        device.process.wait(120)
        card.place(common.KERNEL + (5 << 20), bytes((good[0] ^ 1,)))
        device = trial.Device(program, card.disk, key)
        device.starts("other", "b", "other", version="1.1.0")
        device.is_mark("other", "a", False)
        is_state("other", system="1.1.0", new=False, system_unchosen=True)
        device.quiet("other", LIMIT + 90)
        visit()
        time.sleep(8)
        device.is_mark("other, after the visit", "b", False)
        ok("the kept kernel is damaged: the other system runs, nothing restarts it, and it stays after a visit")

        file, cuts = update("1.5.0"), int(os.environ.get("CUTS", 6))
        begin = time.time()
        install(file)
        device.starts("how long", "a", "trial", page=False)
        whole = time.time() - begin
        device.off()
        done = 0
        for i in range(cuts):
            device = trial.Device(program, card.disk, key)
            device.starts("before the cut", "b", "kept", version="1.1.0")
            with open(os.path.join(work, "cut.log"), "w") as log:
                sending = subprocess.Popen([peep, here(), "update", file], cwd=work, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
                time.sleep(whole * (i + 1) / (cuts + 1))
                device.off()
                sending.wait(60)
            mark = device.mark()
            if mark not in (("b", False), ("b", True)):
                fail("after a cut the mark says %s %s" % mark)
            if mark[1]:  # complete: the next start tries it
                done += 1
                written("1.5.0", "a")
                device = trial.Device(program, card.disk, key)
                device.starts("after a late cut", "a", "trial", page=False)  # the next cut comes before it is kept
                device.off()
        device = trial.Device(program, card.disk, key)
        device.starts("after all cuts", "b", "kept", version="1.1.0")
        install(file)
        device.starts("the update after the cuts", "a", "trial", version="1.5.0")
        written("1.5.0", "a")
        stays("at the end", "a")
        ok("the power is cut at %d moments of an update of %d s: before the mark the old system starts, after it (%d times) the complete new one; "
           "then the same update works" % (cuts, whole, done))
    finally:
        device.off()


if __name__ == "__main__":
    main()
