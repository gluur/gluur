#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Updates of the whole system over the web page, on an eMMC, in QEMU. The choice of the system after a restart is made as in machine.py.

    images/luckfox-picokvm/tests/update.py IMAGE KERNEL SYSTEM SERVER SIGN KEY WORK

IMAGE has the kernel for tests, and a server of the `server` repository that takes the public part of KEY, a test key: a build with the
feature `test-keys` and GLUUR_TEST_KEYS. KERNEL and SYSTEM are the two parts of an update of a newer version, which the image builder
writes beside its image. SERVER is the version of the server in it, and SIGN the program `gluur-sign`. QEMU as for start.py.
"""
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import start  # noqa: E402
from machine import SECRET, Machine, common, fail, mark  # noqa: E402

BOARD = "picokvm"


def main():
    if len(sys.argv) != 8:
        sys.exit(__doc__)
    image, kernel, system, server, sign, key, work = [a if n == 3 else os.path.abspath(a) for n, a in enumerate(sys.argv[1:])]
    os.makedirs(work, exist_ok=True)
    version = re.search(r"-(\d+\.\d+\.\d+.*)\.system$", system).group(1)

    def pack(board, name):
        path = os.path.join(work, name)
        if os.path.exists(path):
            os.remove(path)
        subprocess.run([sign, "test-pack", key, "--system", version, server, board, path, kernel, system], check=True, stdout=subprocess.DEVNULL)
        with open(path, "rb") as f:
            return f.read()

    m = Machine(work, "update", start.disk(work, "update.disk", 8 << 30, image))

    def marks():
        with open(m.disk, "rb") as f:
            found = []
            for sector in mark.FIRST, mark.SECOND:
                f.seek(sector * 512)
                found.append(mark.unpack(f.read(mark.SIZE)))
        return max(c for c in found if c)[1:]

    def install(data):
        permit = m.good("POST", "/api/update/permit", {"password": SECRET})["permit"]
        return m.ask("PUT", "/api/update", data, {"Update-Permit": permit})

    try:
        m.start()
        m.page()
        m.login(first=True)
        before = m.good("GET", "/api/update")["system"]
        status, answer = install(pack("nanokvm-cube", "other.update"))
        if status < 400 or marks() != ("a", False):
            fail("an update for another board: %s %s, mark %s" % (status, answer, marks()))
        start.ok("system %s refuses an update for another board" % before)

        status, answer = install(pack(BOARD, "good.update"))
        if status != 200:
            fail("the update: %s %s" % (status, answer))
        m.restarts(90)
        if (m.system, m.why) != ("b", "trial"):
            fail("after the update %s starts, %s" % (m.system, m.why))
        for at, path in (common.KERNEL_B, kernel), (common.SYSTEM_B, system):
            with open(m.disk, "rb") as f, open(path, "rb") as g:
                f.seek(at)
                want = g.read()
                if f.read(len(want)) != want:
                    fail("system b is not what the update had")
        m.login()
        now = m.good("GET", "/api/update")
        if now["system"] != version:
            fail("the update runs as %s" % now)
        begin = time.time()
        while marks() != ("b", False):
            m.late(begin, "the update does not stay: %s" % (marks(),), 330)
            time.sleep(2)
        start.ok("system %s runs from b and stays, %d s after its page was there. The users are still there" % (version, time.time() - begin))
    finally:
        m.off()


if __name__ == "__main__":
    main()
