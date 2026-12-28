#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Starts without a source of random numbers in the machine, in QEMU from U-Boot on: a new card has to wait for them, and later starts do not.

    images/nanokvm/tests/random_wait.py UBOOT KERNEL IMAGE KEY WORK

As for trial.py. The machine has no virtio-rng, and the seed that QEMU gives to the kernel is taken out.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "lib")]
import common  # noqa: E402
import trial  # noqa: E402

FDT = "/images/fdt-sg2002_licheervnano_sd"
SEEDS = "/var/lib/gluur/seedrng"


def without_seed(write):
    def changed(tree):
        data = tree[FDT]["data"]
        # The name stays, with another first letter, so that no length changes.
        if data.count(b"\0rng-seed\0") != 1:
            trial.fail("no rng-seed in the device tree of QEMU")
        tree[FDT]["data"] = data.replace(b"\0rng-seed\0", b"\0xng-seed\0")
        return write(tree)
    return changed


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    program, linux, image, key, work = map(os.path.abspath, sys.argv[1:])
    os.makedirs(work, exist_ok=True)
    common.write_fit = without_seed(common.write_fit)
    card = trial.Card(linux, image, work, "random", "gluur.limit=900")
    version = card.files["/etc/gluur-system-version"][1].decode().strip()
    d = trial.Device(program, card.disk, key)

    def times(what):
        """Seconds until the settings are mounted and until the kernel has random numbers, and the files with the seed"""
        said = d.run("dmesg; ls %s; cat /proc/uptime" % SEEDS)
        found = [re.search(r"\[ *([0-9.]+)\] " + text, said) for text in (r"EXT4-fs \(mmcblk0p8\): mounted", "random: crng init done")]
        if None in found:
            trial.fail("%s: not both in the messages: %s" % (what, said))
        return [float(f.group(1)) for f in found] + [re.findall(r"(?m)^seed\..*$", said)]

    try:
        d.starts("a new card", "a", "kept", version=version)
        mounted, ready, seeds = times("a new card")
        if ready < mounted:
            trial.fail("this proves nothing: random numbers after %s s, the mount after %s s" % (ready, mounted))
        if seeds != ["seed.credit"]:
            trial.fail("a new card: no seed that counts at the next start: %s" % seeds)
        # The host keys are made after that.
        made = float(d.run("echo $(($(stat -c %%Y /var/lib/gluur/ssh/ssh_host_ed25519_key) - $(date +%%s))) $(cut -d . -f 1 /proc/uptime) | { read -r a b; echo $((a + b)); }".replace("%%", "%")))
        # Two of the three numbers are cut to whole seconds in the wrong direction, so this can be 2 seconds too early.
        if made + 2 < ready:
            trial.fail("host keys after %s s, before the kernel has random numbers (%s s)" % (made, ready))
        print("ok: a new card: the settings are there after %.1f s, random numbers after %.1f s, keys only then" % (mounted, ready), flush=True)
        for what in "a second start", "a third start":
            d.restart()
            d.starts(what, "a", "kept", version=version)
            mounted, ready, seeds = times(what)
            if not mounted <= ready < mounted + 3 or seeds != ["seed.credit"]:
                trial.fail("%s: the mount after %s s, random numbers after %s s, %s" % (what, mounted, ready, seeds))
            print("ok: %s: the settings are there after %.1f s, random numbers after %.1f s" % (what, mounted, ready), flush=True)
    finally:
        d.off()


if __name__ == "__main__":
    main()
