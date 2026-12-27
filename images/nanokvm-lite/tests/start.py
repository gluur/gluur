#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The image for the NanoKVM Lite in QEMU: no power control and no display anywhere, and only its own updates of the system.

    images/nanokvm-lite/tests/start.py UBOOT KERNEL LITE CUBE PROGRAMS WORK

UBOOT, KERNEL, PROGRAMS and WORK as for images/nanokvm/tests/update.py. LITE and CUBE are the two images. QEMU has no pins, so this
does not show that they stay alone: tests/services in the `alpine` repository does.
"""
import json
import os
import re
import sys
import time

sys.dont_write_bytecode = True
TOP = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
sys.path[:0] = [os.path.join(TOP, "lib"), os.path.join(TOP, "images", "nanokvm", "tests")]
import common  # noqa: E402
import ssh  # noqa: E402
from trial import fail  # noqa: E402

INSIDE = """cat /etc/gluur-board; echo "roles $(ps -o args | sed -n 's/^.*gluur role \\([a-z]*\\) .*/\\1/p' | sort -u | tr '\\n' ' ')"
    ps -o args | grep -v grep | grep -o -e '--board [a-z-]*' | sort -u; logread | grep -i -e 'gluur.*display' -e 'gluur.*button' | sed 's/^/log /'"""


def main():
    if len(sys.argv) != 7:
        sys.exit(__doc__)
    program, linux, lite, cube, programs, work = map(os.path.abspath, sys.argv[1:])
    kit = ssh.Kit(linux, programs, work)
    cards = {"nanokvm-lite": kit.card(lite, "lite", "1.0.0"), "nanokvm-cube": kit.card(cube, "cube", "1.0.0")}
    for board, card in cards.items():
        kit.pack(card, "2.0.0", board, board + ".update")
    for board, card in cards.items():
        is_lite, other = board == "nanokvm-lite", next(b for b in cards if b != board)
        o = ssh.Owner(program, card.disk, work)
        o.name = {}  # as gluur-peep does it
        try:
            o.starts(board)
            status, text = o.ask("POST", "/api/setup", {"password": ssh.FIRST})
            if status >= 300:
                fail("%s: setup: %d %s" % (board, status, text))
            o.password = ssh.FIRST
            o.log_in(board)
            user = o.get("/api/state")["user"]
            if ("power" in user["offered"], "power" in user["rights"], o.get("/api/screen")["possible"]) != (not is_lite,) * 3:
                fail("%s: power or display: %s %s" % (board, user, o.get("/api/screen")))
            time.sleep(15)
            o.must(board, True, root=True)
            said = o.ssh(board, ssh.FIRST, INSIDE if is_lite else INSIDE.replace("cat /etc/gluur-board;", "[ ! -e /etc/gluur-board ] || echo mark;"))
            roles = re.search("^roles (.*)$", said, re.M).group(1).split()
            if ("screen" in roles) == is_lite or "web" not in roles or "--board %s\n" % board not in said or said.startswith("nanokvm-lite\n") != is_lite or "mark" in said:
                fail("%s: in the system: %s" % (board, said))
            log = common.start_logs(card.disk)[-1]
            if is_lite and "\nlog " in said or ("NanoKVM Lite: no power control and no display" in log) != is_lite:
                fail("%s: the log: %s %s" % (board, said, log[-2000:]))
            print("ok: %s: roles %s" % (board, " ".join(roles)), flush=True)
            said = kit.peep(o, "update", other + ".update", fails=True)
            time.sleep(5)
            o.device.is_mark("the system for " + other, "a", False)
            if o.get("/api/update")["system"] != "1.0.0":
                fail("%s: took the system for %s" % (board, other))
            print("ok: %s refuses the system for %s: %s" % (board, other, json.dumps(said.strip()[-120:])), flush=True)
            kit.peep(o, "update", board + ".update")
            o.starts("its own system", "b", "trial", "2.0.0")
            kit.visit(o, "its own system", "b", False)
            o.ssh("after the update", ssh.FIRST)
            print("ok: %s takes its own system, and SSH is still on with the same password" % board, flush=True)
        finally:
            o.device.off()
        os.remove(card.disk)


if __name__ == "__main__":
    main()
