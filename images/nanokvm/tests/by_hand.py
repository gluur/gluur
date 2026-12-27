#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Installs a system over SSH with tools/install-over-ssh.sh, in QEMU from U-Boot on: for a device whose own system cannot install one.

    images/nanokvm/tests/by_hand.py UBOOT KERNEL OLD.IMG NEW PEEP WORK

OLD.IMG is on the card. NEW is the name of the new files without their end: NEW.system is used as it is, and NEW.kernel gives the form of
the file for the boot loader; the kernel in it is KERNEL, see kernel.sh. NEW ends in a name like gluur-nanokvm-VERSION. PEEP is the program
gluur-peep of the server: it opens the page, and after that the new system has to stay.

If KERNEL is one for eject.py, the USB port is tested too: the computer has to see the number of the system that runs, before the update,
after it, and after going back. WORDS="rootdelay=40" makes each start 40 s late.
"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
os.environ["MORE"] = "USB_DUMMY_HCD BLK_DEV_SR CDROM"  # what kernel.py lets pass
import common  # noqa: E402
import ssh  # noqa: E402
import trial  # noqa: E402
import usb  # noqa: E402

TOOL = os.path.join(HERE, "..", "..", "..", "tools", "install-over-ssh.sh")


def main():
    if len(sys.argv) != 7:
        sys.exit(__doc__)
    program, linux, image, new, peep, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    begin = time.time()

    def ok(text):
        print("ok: %s [%d s]" % (text, time.time() - begin), flush=True)

    card = trial.Card(linux, image, work, "hand", "gluur.limit=900 " + os.environ.get("WORDS", ""))
    files = os.path.join(work, os.path.basename(new))
    with open(files + ".kernel", "wb") as f:
        f.write(card.kernel)
    common.copy(new + ".system", files + ".system")
    old_number, new_number = (re.search(r"(?m)^gluur_usb_id=(.*)$", f["/etc/conf.d/gluur"][1].decode()).group(1)
                              for f in (card.files, common.system(new + ".system", 0)))
    with open(linux, "rb") as f:
        with_usb = b"dummy_hcd" in f.read()
    old_version = card.files["/etc/gluur-system-version"][1].decode().strip()
    new_version = os.path.basename(new).split("-", 2)[2]
    with open(files + ".system", "rb") as f:
        new_system = f.read()

    o = ssh.Owner(program, card.disk, work)

    def install(what, name, *words, fails=None):
        options = o.command()[1:-1]
        r = subprocess.run(["bash", TOOL, *words, name, "root@127.0.0.1", *options], env=o.surroundings(ssh.FIRST), text=True,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
        said = r.stdout + r.stderr
        if (r.returncode != 0) != bool(fails) or (fails or "") not in said:
            ssh.fail("%s: %d %s" % (what, r.returncode, said))
        return said

    try:
        o.starts("first start")
        status, text = o.ask("POST", "/api/setup", {"name": "owner", "password": ssh.FIRST})
        if status >= 300:
            ssh.fail("setup: %d %s" % (status, text))
        o.password = ssh.FIRST
        o.log_in("setup")
        time.sleep(15)
        # In v0.1.0-rc.1 root sometimes does not get the first password. The next login to the page repairs that.
        lost = 0
        while not o.get("/api/ssh")["root"] and lost < 5:
            lost += 1
            o.log_in("root has no password")
            time.sleep(20)
        if lost:
            print("    the old system: root had no password after the setup, and has it after %d more logins" % lost, flush=True)
        o.must("on", True, root=True)
        if with_usb:
            usb.check("the old system", o, ssh.FIRST, old_number)
            ok("the computer sees %s; keyboard, both mice and the drive work" % old_number)
        # Settings of the owner, which both systems read
        o.ssh("settings", ssh.FIRST, "printf '%s\\n' 'gluur_options=\"--screen-upside-down on\"' > /var/lib/gluur/gluur.conf")
        ok("the old system runs, version %s, with SSH" % old_version)

        lite = os.path.join(work, "gluur-nanokvm-lite-" + new_version)
        for end in ".kernel", ".system":
            common.copy(files + end, lite + end)
        install("a system for another board", lite, fails="this device needs a system for nanokvm")
        o.device.is_mark("after that", "a", False)
        print(install("by hand", files, "--restart"), end="")
        o.device.is_mark("before the restart", "a", True)
        if card.bytes(common.SYSTEM_B, len(new_system)) != new_system or card.bytes(common.KERNEL_B, len(card.kernel)) != card.kernel:
            ssh.fail("the card has something else")
        ok("the files are on the card, and the mark says: once")

        o.starts("trial", "b", "trial")
        with open(os.path.join(work, "gluur-peep.password"), "w") as f:
            f.write(ssh.FIRST)
        subprocess.run([peep, "127.0.0.1:%d" % o.device.web, "visit", o.get("/api/update")["version"]], cwd=work, check=True, timeout=300,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        end = time.time() + 60
        while o.device.mark() != ("b", False):
            if time.time() > end:
                ssh.fail("a visit does not keep the new system, the mark says %s, the page %s" % (o.device.mark(), o.get("/api/update")))
            time.sleep(2)
        said = o.ssh("the new system", ssh.FIRST, "cat /etc/gluur-system-version")
        if said.strip() != new_version:
            ssh.fail("version %s runs" % said)
        ok("system %s runs with the same user and password, and stays after a visit to the page" % new_version)
        said = o.ssh("the server", ssh.FIRST, "tr '\\0' ' ' < /proc/$(pgrep -o -x gluur)/cmdline")
        if "--screen-upside-down on" not in said or "--usb-id %s " % new_number not in said:
            ssh.fail("the settings of the owner do not count in the new system: %s" % said)
        if with_usb:
            usb.check("the new system", o, ssh.FIRST, new_number)
            ok("the computer sees %s; keyboard, both mice and the drive work" % new_number)
        o.power()
        o.starts("after the plug", "b", "kept", version=new_version)
        ok("it starts again after pulling the plug, and the page says its version")
        status, text = o.ask("POST", "/api/update/back", {"system": True, "password": ssh.FIRST})
        if status != 200:
            ssh.fail("back: %d %s" % (status, text))
        o.starts("back in the old system", "a", "trial", version=old_version)
        if with_usb:
            usb.check("back in the old system", o, ssh.FIRST, old_number)
        ok("the button in the page goes back to %s%s" % (old_version, ", with %s" % old_number if with_usb else ""))
    finally:
        o.device.off()


if __name__ == "__main__":
    main()
