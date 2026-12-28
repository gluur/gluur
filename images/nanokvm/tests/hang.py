#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Systems that hang, in QEMU from U-Boot on. A watchdog that counts must get the device out of it.

    images/nanokvm/tests/hang.py UBOOT KERNEL IMAGE KEY WORK

UBOOT, KEY and WORK as for trial.py. KERNEL is a kernel of Linux 7 from kernel.sh, whose watchdog runs from the start of its driver on: the kernel
feeds it for 180 seconds, and from then on only a program can do that. It is a device of QEMU that resets the machine.

This proves nothing about a kernel that hangs before that driver, and about the watchdog of the chip.
"""
import os
import re
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import trial  # noqa: E402
from trial import MUTE, fail  # noqa: E402

LIMIT, HUNG = 300, 60


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    card = trial.Card(linux, image, work, "hang", "gluur.limit=%d gluur.hung=%d" % (LIMIT, HUNG))
    if b"i6300ESB" not in card.kernel or b"Software Watchdog Timer" in card.kernel:
        fail("this kernel has another watchdog than the one that counts")
    card.files["/usr/bin/forever"] = 0o100755, b"#!/bin/busybox sh\nwhile :; do /bin/busybox sleep 1000; done\n"
    never = {"/sbin/init": b"/usr/bin/forever"}
    card.system("a")
    card.system("b", never)
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    device = trial.Device(program, card.disk, key)

    def hard(what):
        if "Requesting system reboot" in device.end:
            fail("%s: not the watchdog, but a program restarted it: %s" % (what, device.end[-2000:]))

    try:
        device.starts("start", "a", "kept", page="ssh")
        said = device.run("ls -l /proc/[0-9]*/fd 2> /dev/null | grep -c /dev/watchdog; dmesg | grep -i 6300; pgrep -f 'gluur-card guard'")
        if not re.match(r"1\n", said) or "i6300" not in said.lower():
            fail("the watchdog: " + said)
        device.quiet("the kept system", 300)
        ok("a system runs longer than the kernel feeds the watchdog: one program has it")

        device.restart("gluur-card mark a yes")
        device.starts("never a program", "b", "trial", page=False)
        took = device.starts("after that", "a", "kept", 400, page="ssh")
        hard("never a program")
        if not 170 <= took <= 260:
            fail("the watchdog came after %d s" % took)
        ok("a trial where no program ever starts: the kept system starts after %d s" % took)

        card.system("b")
        device.restart("gluur-card mark a yes")
        device.starts("the guard stops", "b", "trial", page="ssh")
        device.run("gluur-card mark a no; pkill -STOP -f 'gluur-card guard'")
        took = device.starts("after the guard", "a", "kept", 200, page="ssh")
        hard("the guard stops")
        ok("the guard hangs during a trial: the kept system starts after %d s" % took)

        # A server that runs and says nothing, in the system that is kept
        card.system("b", MUTE)
        device.restart("gluur-card mark b no")
        device.starts("the server is mute", "b", "kept", page="ssh")
        took = device.starts("once more", "b", "kept", HUNG + 300, page="ssh")
        if "Requesting system reboot" not in device.end:
            fail("the restart was not in order: " + device.end[-2000:])
        device.quiet("the second time", 6 * HUNG)
        said = device.run("ls /var/lib/gluur/server-hung; logread | grep gluur:")
        if "already" not in said:
            fail("the log does not say it: " + said)
        ok("the kept server says nothing: one restart in order after %d s, and no other" % took)

        # Somebody stops the server
        card.system("a")
        device.restart("gluur-card mark a no; rm /var/lib/gluur/server-hung")
        device.starts("a good one again", "a", "kept", page="ssh")
        device.run("rc-service gluur stop > /dev/null 2>&1; pgrep -x gluur || :")
        device.quiet("without a server", 6 * HUNG)
        device.run("rc-service gluur start > /dev/null 2>&1")
        time.sleep(30)
        device.run("test ! -e /var/lib/gluur/server-hung; pkill -STOP -x gluur")
        device.quiet("a server that somebody stopped", 4 * HUNG)
        ok("somebody stops the server: no restart")
    finally:
        device.off()


if __name__ == "__main__":
    main()
