#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Starts a complete image in QEMU, from an eMMC with and without a card, and from a card.

    images/luckfox-picokvm/tests/start.py IMAGE WORK [GROUP]...

GROUP: emmc, settings, reset, card. Without one, all run side by side. IMAGE has the kernel for tests: see machine.py, also for what this does not
show. QEMU=COMMAND names another program than qemu-system-arm, with its options. Needs e2fsprogs.
"""
import concurrent.futures
import os
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from machine import SECRET, Machine, common, fail  # noqa: E402
import fat16  # noqa: E402

GB = 1 << 30


def ok(text):
    print("ok    " + text, flush=True)


def disk(work, name, size, image=None):
    path = os.path.join(work, name)
    if image:
        common.copy(image, path)
    else:
        open(path, "wb").close()
    os.truncate(path, size)
    return path


def fat_card(work, name, label, files):
    """A card as a camera makes it: one partition with FAT16"""
    path = disk(work, name, 1 * GB)
    data, _ = fat16.make(65535, label, list(files.items()))
    table = bytearray(512)
    table[446:462] = bytes((0, 0, 0, 0, 6, 0, 0, 0)) + (2048).to_bytes(4, "little") + (len(data) // 512).to_bytes(4, "little")
    table[510:] = b"\x55\xaa"
    with open(path, "r+b") as f:
        f.write(table)
        f.seek(1 << 20)
        f.write(data)
    return path


def content(path):
    return subprocess.run(["sha256sum", path], check=True, stdout=subprocess.PIPE).stdout.split()[0]


def is_state(what, got, **want):
    wrong = {k: got.get(k) for k, v in want.items() if got.get(k) != v}
    if wrong:
        fail("%s: %s, not %s" % (what, wrong, want))


def emmc(image, work):
    """The life of a device with an eMMC, and a card that comes and goes"""
    m = Machine(work, "emmc", disk(work, "emmc.disk", 8 * GB, image))
    try:
        m.start()
        took = m.page()
        m.login(first=True)
        is_state("no card", m.card_is("none"), possible=True, on="device")
        m.put_in("inner.img", b"inner" * 1000)
        ok("eMMC: the page is there after %d s (emulated), images are in the eMMC" % took)

        m.card = fat_card(work, "camera", "HOLIDAY", {"PICTURE.JPG": b"picture"})
        before = content(m.card)
        m.tell("system_powerdown")
        time.sleep(3)
        m.off()
        m.start()
        m.page()
        m.login()
        other = m.card_is("other")
        is_state("a card of a camera", other, on="device", contents="vfat HOLIDAY")
        if m.images() != ["inner.img"] or content(m.card) != before:
            fail("the card of a camera was changed, or is in use: %s" % m.images())
        ok("a card with other files is not used and not changed")

        for wrong in "0" * 32, "":
            if m.ask("POST", "/api/card", {"erase": wrong})[0] != 409:
                fail("erased a card with another id")
        for wrong in {}, {"password": "Another-word-9"}:
            if m.ask("POST", "/api/card", {"erase": other["id"], **wrong})[0] != 403:
                fail("erased a card without the right password")
        if content(m.card) != before:
            fail("the card was changed")
        m.good("POST", "/api/card", {"erase": other["id"], "password": SECRET})
        m.restarts()
        m.login()
        used = m.card_is("used")
        is_state("after erasing", used, on="card", unseen=1)
        if m.images():
            fail("images on a new card: %s" % m.images())
        m.put_in("outer.img", b"outer" * 1000)
        ok("after a yes with the password the card is erased, the device restarts, and images are on the card; the one in the eMMC is counted")

        m.tell("eject -f disk1")
        is_state("taken out", m.card_is("gone"), id=None)
        m.good("GET", "/api/state")
        m.good("GET", "/api/network")
        status, answer = m.ask("GET", "/api/images")
        ok("the card taken out: the page still works; images: %s %s" % (status, answer))

        m.tell("change disk1 %s raw" % m.card)
        time.sleep(8)
        m.good("POST", "/api/card", {})
        m.restarts()
        m.login()
        m.card_is("used")
        if m.images() != ["outer.img"]:
            fail("the card is back, images: %s" % m.images())
        ok("the card put back, and a restart from the page: its images are there again")

        m.off()
        with open(m.card, "r+b") as f:
            f.seek((1 << 20) + 1024)
            f.write(bytes(1024))  # its superblock
        m.start()
        m.page()
        m.login()
        # Without a superblock it is just a card with something on it.
        is_state("damaged", m.card_is("other"), on="device")
        m.card = None
        m.off()
        m.start()
        m.page()
        m.login()
        m.card_is("none")
        if m.images() != ["inner.img"]:
            fail("without the card: %s" % m.images())
        ok("a damaged card is not used, and without a card the images of the eMMC are there again")
    finally:
        m.off()


def settings(image, work):
    """gluur.toml on a card, for a device whose own small drive nobody can reach"""
    toml = b'[admin]\nname = "chief"\npassword = "Another-word-2"\n'
    m = Machine(work, "settings", disk(work, "settings.disk", 8 * GB, image), fat_card(work, "gluur", "GLUUR", {"gluur.toml": toml}))
    try:
        m.start()
        m.page()
        if m.ask("POST", "/api/setup", {"name": "stranger", "password": "Another-word-3"})[0] < 400:
            fail("a stranger became administrator")
        m.good("POST", "/api/login", {"name": "chief", "password": "Another-word-2"})
        m.off()
        with open(m.card, "rb") as f:
            f.seek(1 << 20)
            files = fat16.read(f.read(65535 * 512))
        if any(n.lower() == "gluur.toml" for n in files) or not any("result" in n.lower() for n in files):
            fail("on the card afterwards: %s" % sorted(files))
        ok("settings from a card with the name GLUUR: the administrator is there, and the file with the password is gone")
    finally:
        m.off()


def reset(image, work):
    """The file factory-reset on a card with the name GLUUR, for a device with an eMMC"""
    toml = b'[admin]\nname = "chief"\npassword = "Another-word-2"\n'
    m = Machine(work, "reset", disk(work, "reset.disk", 8 * GB, image))
    try:
        m.start()
        m.page()
        m.login(first=True)
        m.put_in("inner.img", b"inner" * 1000)
        m.tell("system_powerdown")
        time.sleep(3)
        m.off()

        m.card = fat_card(work, "other", "HOLIDAY", {"factory-reset": b""})
        m.start()
        m.page()
        m.login()
        m.off()
        ok("the file factory-reset on a card with another name: nothing is erased")

        m.card = fat_card(work, "again", "GLUUR", {"factory-reset.txt": b"", "gluur.toml": toml})
        m.start()
        m.page()
        if m.ask("POST", "/api/setup", {"name": "stranger", "password": "Another-word-3"})[0] < 400:
            fail("a stranger is faster than gluur.toml")
        if m.ask("POST", "/api/login", {"name": "owner", "password": SECRET})[0] == 200:
            fail("the old user is still there")
        m.good("POST", "/api/login", {"name": "chief", "password": "Another-word-2"})
        if m.images() != ["inner.img"]:
            fail("images after the reset: %s" % m.images())
        m.off()
        with open(m.card, "rb") as f:
            f.seek(1 << 20)
            files = {n.lower() for n in fat16.read(f.read(65535 * 512))}
        if files & {"factory-reset.txt", "gluur.toml"}:
            fail("on the card afterwards: %s" % sorted(files))
        ok("the file factory-reset.txt on a card with the name GLUUR: the old user is gone, gluur.toml is imported after that, and images stay")
    finally:
        m.off()


def card(image, work):
    """The same image on a card. The kernel of a board does not see the eMMC then."""
    m = Machine(work, "card", None, disk(work, "card.disk", 8 * GB, image))
    try:
        m.start()
        took = m.page()
        m.login(first=True)
        is_state("a system on a card", m.good("GET", "/api/card"), possible=False)
        m.put_in("one.img", b"1" * 1000)
        ok("from a card: the page is there after %d s, and says nothing about cards" % took)
    finally:
        m.off()


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    image, work = map(os.path.abspath, sys.argv[1:3])
    os.makedirs(work, exist_ok=True)
    groups = [globals()[n] for n in sys.argv[3:] or ("emmc", "settings", "reset", "card")]
    with concurrent.futures.ThreadPoolExecutor() as pool:
        for running in [pool.submit(g, image, work) for g in groups]:
            running.result()


if __name__ == "__main__":
    main()
