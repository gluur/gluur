#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026, The Gluur authors
"""The factory reset of a NanoKVM image, in QEMU from U-Boot on: from the server's wish, from the file on the card, and with the power cut.

    images/nanokvm/tests/reset.py UBOOT KERNEL IMAGE KEY WORK

As for trial.py. The wish is written here as the server writes it; the button in the page is tested with the server.
CUTS=N cuts the power N times, 12 without it: before the reset, at moments from its first message on, and after it.

A reset also removes the key on the first partition, with which these tests log in. So they put it on the volume GLUUR first, together
with an [admin], and the device imports both after the reset. The first test does not: there only the page is left.
"""
import http.client
import os
import re
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import fat16  # noqa: E402
import start as page_of  # noqa: E402
import trial  # noqa: E402
from trial import MUTE, fail  # noqa: E402

LIMIT = 220  # seconds of a trial, as in trial.py
WISH = "/var/lib/gluur/state/system/factory-reset"
TOML = b'[admin]\nname = "chief"\npassword = "Another-word-2"\n'
STAYS = {"fip.bin", "uenv.txt"}  # on the first partition
MESSAGE = "factory reset: "
SIZE = common.MARK - common.SETTINGS


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    card = trial.Card(linux, image, work, "reset", "gluur.limit=%d" % LIMIT)
    card.system("a")
    card.system("b", MUTE)
    with open(key + ".pub", "rb") as f:
        public = f.read()
    last = time.time()

    def ok(text):
        nonlocal last
        print("ok: %s [%d s]" % (text, time.time() - last), flush=True)
        last = time.time()

    def ask(method, path, body=None):
        try:
            return page_of.ask(d.web, method, path, body)[0]
        except (OSError, http.client.HTTPException):
            return 0

    def page(what, limit=300):
        end = time.time() + limit
        while ask("GET", "/") != 200:
            if time.time() > end:
                fail("%s: no page: %s" % (what, d.text()[-3000:]))
            time.sleep(2)

    def on_card(boot=None, settings=None):
        """Adds files to the first partition and to GLUUR. The device is off."""
        if boot:
            files = page_of.fat_files(card.disk)
            card.place(512, fat16.make(65535, "boot", list({**files, **boot}.items()))[0])
        if settings:
            files = fat16.read(card.bytes(common.SETTINGS, SIZE))
            card.place(common.SETTINGS, fat16.make(SIZE // 512, "GLUUR", list({**files, **settings}.items()))[0])

    def names(where):
        files = page_of.fat_files(card.disk) if where == "boot" else fat16.read(card.bytes(common.SETTINGS, SIZE))
        return {n.lower() for n in files}

    def listed(folder):
        """The names in a folder of the partition for settings. The device is off, and after a cut its journal was not read yet."""
        return {line.split("/")[5] for line in common.state(card.disk, "ls -p " + folder).decode(errors="replace").splitlines() if line.count("/") > 5} - {".", "..", ""}

    def use(files=300):
        """Makes the device one that was in use, with something in each place. Returns its host key."""
        d.run("""cd /var/lib/gluur && for i in $(seq %d); do echo old > state/web/old-$i; echo old > log/old-$i; done
            mkdir -p versions/0.0.1 /data/images && echo old > versions/0.0.1/gluur && echo ended > versions/retired && chmod 600 versions/retired
            echo 'gluur_clock_every=1800' > gluur.conf; echo old > own-file; echo old > /data/images/old.iso; echo old > /data/other
            mkdir -p -m 700 state/system; (umask 077; echo old-name > state/system/hostname; echo off > state/system/time-dhcp; echo 15 > state/system/usb-drive-minutes); sync; /usr/lib/gluur/system-changed""" % files)
        return d.run("cat /var/lib/gluur/ssh/ssh_host_ed25519_key.pub")

    def for_later():
        """The key and an administrator on the volume GLUUR, while the device runs"""
        d.run("""mkdir -p /run/p3 && mknod /dev/p3.node b $(tr : ' ' < /sys/class/block/mmcblk0p3/dev) && mount -t vfat /dev/p3.node /run/p3 &&
            echo '%s' > /run/p3/authorized_keys && printf '%s' > /run/p3/gluur.toml && umount /run/p3 && rm /dev/p3.node"""
              % (public.decode().strip(), TOML.decode().replace("\n", "\\n")))

    def wish(text, taken=True):
        begin = time.time()
        said = d.run("(umask 077; echo '%s' > %s.new && sync && mv %s.new %s && sync); /usr/lib/gluur/system-changed; echo $?" % (text, WISH, WISH, WISH))
        if (said.split()[-1] == "0") != taken or time.time() - begin > 25:
            fail("the wish %r: %s after %d s" % (text, said, time.time() - begin))

    def is_new(what, images, old_key=None):
        """With SSH, after the import from GLUUR"""
        said = d.run("""cd /var/lib/gluur; ls -a; echo =; ls -a versions; echo =; ls /data/images; echo =; ls /data; echo =
            cat versions/retired; stat -c '%a %u' versions/retired; echo =; cat /run/gluur-factory-reset; hostname; echo "idle:$(gluur-card idle)"; ls state/system; find state log | grep -c old- || :""")
        top, versions, inside, data, retired, rest = [set(p.split()) for p in said.split("=\n")]
        if top & {"state.old", "own-file", "gluur.conf", "boot-not-erased"} or "0.0.1" in versions or "old-name" in rest or not said.endswith("\n0\n") or "possible" not in rest:
            fail("%s: something is left: %s" % (what, said))
        if "idle:" not in rest or rest & {"time-dhcp", "clock", "usb-drive-minutes", "usb-drive-now"}:
            fail("%s: the time servers or the USB drive: %s" % (what, said))
        if retired != {"ended", "600", "0"} or "other" not in data or ("old.iso" in inside) != images:
            fail("%s: images or ended keys: %s" % (what, said))
        if old_key and d.run("cat /var/lib/gluur/ssh/ssh_host_ed25519_key.pub") == old_key:
            fail("%s: the host key is the old one" % what)
        if ask("POST", "/api/setup", {"name": "stranger", "password": "Another-word-3"}) < 400:
            fail("%s: a stranger is faster than gluur.toml" % what)
        if ask("POST", "/api/login", {"name": "owner", "password": page_of.SECRET}) == 200 or ask("POST", "/api/login", {"name": "chief", "password": "Another-word-2"}) != 200:
            fail("%s: the users" % what)

    def new_key():
        """The next start has another host key."""
        if os.path.exists(d.known):
            os.remove(d.known)

    d = trial.Device(program, card.disk, key)
    try:
        d.starts("a new card", "a", "kept")
        page_of.ask(d.web, "POST", "/api/setup", {"name": "owner", "password": page_of.SECRET})
        time.sleep(10)
        if d.run("stat -c %a /run/gluur-factory-reset; cat /run/gluur-factory-reset") != "644\npossible\n":
            fail("the page does not offer it")
        folders = d.run("stat -c '%n %a %u %g' /var/lib/gluur/state /var/lib/gluur/versions /var/lib/gluur/ssh")
        use()
        for text in "erase all", "", "images":
            wish(text, taken=False)
            if d.run("ls /var/lib/gluur/state/system").find("factory-reset") >= 0:
                fail("the wish %r is still there" % text)
        d.quiet("wrong wishes", 15)
        mark = d.mark()
        systems = card.bytes(common.SYSTEM, 1 << 20), card.bytes(common.SYSTEM_B, 1 << 20)
        ok("a new device offers the reset; another text is deleted and does nothing")

        # Nobody helps this one: only the page is there afterwards.
        # The USB drive is asked for at the same time: the reset wins, and the drive does not open.
        if d.run("gluur-card idle").strip() != "15":
            fail("the time of the USB drive is not in the mark")
        d.run("(umask 077; echo open > /var/lib/gluur/state/system/usb-drive-now); gluur-card drive")
        wish("erase")
        if d.run("gluur-card mark").split()[1:] != ["a", "no"]:
            fail("the wish for the USB drive is still in the mark")
        d.starts("the reset", "a", "kept", page=False)
        if "Requesting system reboot" not in d.end:
            fail("the restart was not in order: " + d.end[-2000:])
        page("the reset")
        if MESSAGE + "complete" not in d.text():
            fail("the console does not say it: " + d.text()[-3000:])
        if d.run("true", check=False) is not None:
            fail("the key on the first partition still logs in")
        if ask("POST", "/api/login", {"name": "owner", "password": page_of.SECRET}) == 200:
            fail("the old user is still there")
        if ask("POST", "/api/setup", {"name": "owner", "password": page_of.SECRET}) != 200:
            fail("the first visitor cannot set up the device")
        time.sleep(20)
        if d.mark() != mark or systems != (card.bytes(common.SYSTEM, 1 << 20), card.bytes(common.SYSTEM_B, 1 << 20)):
            fail("the mark or a system is another one")
        d.off()
        if names("boot") & {"authorized_keys"} or STAYS - names("boot"):
            fail("on the first partition: %s" % names("boot"))
        on_card(settings={"authorized_keys": public})
        d = trial.Device(program, card.disk, key)
        d.starts("a look inside", "a", "kept")
        if d.run("stat -c '%n %a %u %g' /var/lib/gluur/state /var/lib/gluur/versions /var/lib/gluur/ssh") != folders:
            fail("other folders than on a new card")
        if d.run("gluur-card idle").strip():
            fail("the time of the USB drive is still in the mark")
        if d.run("cat /data/images/old.iso /var/lib/gluur/versions/retired; ls /var/lib/gluur/versions | grep -c 0.0.1 || :") != "old\nended\n0\n":
            fail("images or ended keys are gone")
        ok("the wish of the server: a restart, all settings and the key on the first partition are gone, and the first visitor becomes the administrator; images, both systems and the mark stay")

        old = use()
        for_later()
        wish("erase images")
        new_key()
        d.starts("with images", "a", "kept")
        is_new("with images", False, old)
        ok("with images: they are gone, and nothing else in /data. The [admin] in gluur.toml is faster than a visitor")

        for where, name in ("boot", "Factory-Reset"), ("settings", "factory-reset.txt"):
            old = use()
            d.run("sync")
            d.off()
            new = {"authorized_keys": public, "gluur.toml": TOML}
            on_card(boot={name: b"please"} if where == "boot" else None, settings={**new, name: b""} if where == "settings" else new)
            d = trial.Device(program, card.disk, key)
            d.starts("a file on " + where, "a", "kept")
            is_new("a file on " + where, True, old)
            again = d.run("cat /var/lib/gluur/ssh/ssh_host_ed25519_key.pub")
            d.restart()
            d.starts("after a file on " + where, "a", "kept")
            if d.run("cat /var/lib/gluur/ssh/ssh_host_ed25519_key.pub") != again:
                fail("the file on %s counts twice" % where)
            if d.run("ls /boot | grep -i factory", check=False):
                fail("the file is still there")
        ok("the file factory-reset on the first partition and factory-reset.txt beside gluur.toml: once each, and images stay")

        # A trial that the server does not confirm
        old = use()
        d.run("mount -o remount,rw /boot && echo > /boot/factory-reset && sync && mount -o remount,ro /boot")
        d.restart("gluur-card mark a yes")
        d.starts("a trial", "b", "trial", page="ssh")
        if d.run("cat /var/lib/gluur/ssh/ssh_host_ed25519_key.pub; ls /boot | grep factory") != old + "factory-reset\n":
            fail("a reset during a trial")
        wish("erase", taken=False)
        d.quiet("a wish during a trial", 15)
        for_later()
        new_key()
        d.starts("after the trial", "a", "kept", LIMIT + 400)
        is_new("after the trial", True, old)
        d.run("gluur-card mark a yes")
        wish("erase", taken=False)
        d.run("gluur-card mark a no")
        ok("refused during a trial and before one; the file waits until the trial is over")

        cuts, seen = int(os.environ.get("CUTS", 12)), {}
        for i in range(cuts):
            what = "cut %d" % (i + 1)
            old = use(3000)
            for_later()
            wish("erase images" if i % 2 else "erase")
            d.starts(what, "a", "kept", page=False)
            if i == 0:
                time.sleep(0.5)  # the kernel only
            else:
                end = time.time() + 300
                while MESSAGE + "erasing" not in d.text()[d.seen:]:
                    if time.time() > end:
                        fail(what + ": no reset: " + d.text()[-3000:])
                    time.sleep(0.005)
                time.sleep((i - 1) * 0.25)
            done = MESSAGE + "complete" in d.text()[d.seen:]
            d.off()
            top = listed("/")
            state = "complete" if done else "in the middle" if "state.old" in top else "before"
            seen[state] = seen.get(state, 0) + 1
            print("    %s: %s; %s" % (what, state, " ".join(sorted(top))), flush=True)
            d = trial.Device(program, card.disk, key)
            d.starts("after " + what, "a", "kept")
            is_new("after " + what, not i % 2, old)
            if re.search(r"UNEXPECTED|NOT USED", d.run("cat /run/gluur-fsck.txt; logread")):
                fail(what + ": a damaged file system")
        if "in the middle" not in seen:
            fail("no cut was in the middle of a reset: %s. Take more CUTS" % seen)
        ok("the power is cut %d times (%s): the next start always has the new device" % (cuts, ", ".join("%s: %d" % s for s in seen.items())))
    finally:
        d.off()


if __name__ == "__main__":
    main()
