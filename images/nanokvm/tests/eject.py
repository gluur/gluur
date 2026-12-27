#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""A Linux computer that locks the virtual CD, in QEMU: the kernel of the device must be able to take the disk out by force.

    MORE="USB_DUMMY_HCD BLK_DEV_SR CDROM" images/nanokvm/tests/kernel.sh ...      # makes KERNEL
    images/nanokvm/tests/eject.py UBOOT KERNEL IMAGE KEY WORK

KERNEL has a USB port whose other end is in the same machine. So the device is also the computer that it is plugged into. IMAGE was built
with KEY.pub as authorized_keys and has a USB number. The server makes the drive; the disk is changed here as the user of its drive role.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
os.environ["MORE"] = "USB_DUMMY_HCD BLK_DEV_SR CDROM"  # what kernel.py lets pass
import trial  # noqa: E402

LUN = "/sys/kernel/config/usb_gadget/*/functions/mass_storage.*/lun.0"


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    card = trial.Card(linux, image, work, "eject", "gluur.limit=900")
    version = card.files["/etc/gluur-system-version"][1].decode().strip()
    d = trial.Device(program, card.disk, key)

    def drive(what, command, refused=""):
        """As the user of the drive role, in the folder of the CD drive"""
        said = d.run("cd %s && su -s /bin/sh gluur-drive -c '%s' 2>&1; echo status $?" % (LUN, command))
        if said.rstrip().endswith("status 0") == bool(refused) or refused not in said:
            trial.fail("%s: %s" % (what, said))

    def waits(what, command, want):
        said = None
        for _ in range(30):
            said = d.run(command + " 2>&1", check=False)
            if said is not None and said.strip() == want:
                return
            time.sleep(1)
        trial.fail("%s: %s, not %s\n%s" % (what, said, want, d.run("dmesg | tail -n 30")))

    try:
        d.starts("start", "a", "kept", version=version)
        waits("the computer sees no CD drive", "ls /dev/sr0", "/dev/sr0")
        waits("the owner of the files", "cd %s && stat -c %%U file forced_eject | sort -u" % LUN, "gluur-drive")
        d.run("mkdir -p /data/images; chmod 755 /data/images; for n in 1 2; do f=/data/images/test$n.iso; yes disk$n | head -c 4096000 > $f; chmod 644 $f; done")
        drive("insert", "echo /data/images/test1.iso > file")
        waits("the first disk", "head -c 5 /dev/sr0", "disk1")
        print("ok: the server makes the drive, its drive role may change the disk, and the computer reads it", flush=True)

        # Linux locks the drive as long as somebody has it open.
        d.run("(exec 3< /dev/sr0; exec sleep 600) > /dev/null 2>&1 < /dev/null & sleep 3")
        drive("a normal eject of a locked disk", "echo > file", "busy")
        waits("after that", "cat %s/file" % LUN, "/data/images/test1.iso")
        print("ok: the computer has locked the drive, and a normal eject is refused", flush=True)

        drive("by force", "echo 1 > forced_eject")
        waits("after the force", "cat %s/file" % LUN, "")
        if d.run("dd if=/dev/sr0 bs=2048 count=1 skip=1500 2> /dev/null | grep disk", check=False):
            trial.fail("the computer can still read the disk")
        print("ok: with forced_eject the disk comes out", flush=True)

        drive("insert again", "echo /data/images/test2.iso > file")
        d.run("pkill -x -f 'sleep 600'; sleep 2")
        waits("the second disk", "head -c 5 /dev/sr0", "disk2")
        drive("a normal eject", "echo > file")
        said = d.run("dmesg")
        if any(w in said for w in ("Oops", "BUG:", "WARNING:")):
            trial.fail("the kernel: " + said[-3000:])
        print("ok: another disk can be inserted and read, and an unlocked one comes out normally", flush=True)
    finally:
        d.off()


if __name__ == "__main__":
    main()
