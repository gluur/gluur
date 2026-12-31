#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Puts the kernel of this repository into the inputs of an image: boot.sd, modules/ and the licence texts.

    tools/kernel.py DEVICE INPUTS                  builds it with soc/build.sh, which needs x86-64 Linux, and takes that
    tools/kernel.py DEVICE INPUTS PACKAGE          takes a finished package, the folder "pkg" of such a build
    tools/kernel.py --list DEVICE INPUTS PACKAGE   writes its checksums into parts.lock too: from then on images are made with this kernel

Without --list the kernel must be the one in parts.lock. The same source gives the same files on every computer, so a build of the commit in
parts.lock is that kernel. The firmware of the encoder is in firmware/, and must be the one of the package. A kernel that is already in INPUTS is
replaced.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
TOP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(TOP, "lib"))
import build  # noqa: E402
import define  # noqa: E402
import parts  # noqa: E402

CHIPS = {"nanokvm": "sg200x", "nanokvm-lite": "sg200x"}
KERNEL, MODULES, FIRMWARE = "kernel", "modules", "h264-firmware"
LICENCES = "licences/kernel-and-firmware.txt"
REPOSITORY = "https://github.com/gluur/gluur"


def fail(text):
    sys.exit("kernel: " + text)


def read_package(folder):
    """Path -> content, all as its own list of checksums says"""
    files = build.files_below(folder)
    if "SHA256SUMS" not in files:
        fail("%s is no package: it has no SHA256SUMS" % folder)
    listed = {}
    for line in files.pop("SHA256SUMS").decode().splitlines():
        value, name = line.split(None, 1)
        listed[os.path.normpath(name.lstrip("*"))] = value
    have = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    if have != listed:
        fail("not as in SHA256SUMS: " + " ".join(sorted(n for n in {*have, *listed} if have.get(n) != listed.get(n))))
    return files


def licences(module, package):
    texts = [build.read(define.own(module, "kernel-licences.txt")).decode()]
    for title, name in ("GNU General Public License, version 2", "GPL-2.0"), ("coda980.bin, and the loader in front of the kernel", "BSD-3-Clause"):
        texts.append("\n===== %s =====\n\n%s" % (title, package["licenses/" + name].decode()))
    return "\n".join(texts).encode()


def last_change(*paths):
    """The commit that a build of these folders belongs to"""
    def git(*args):
        return subprocess.run(["git", "-C", TOP, *args], text=True, capture_output=True, check=True).stdout.strip()
    if git("status", "--porcelain", "--", *paths):
        fail("there are changes in %s that are not committed" % " ".join(paths))
    return git("log", "-1", "--format=%H", "--", *paths)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("device", choices=sorted(CHIPS))
    p.add_argument("inputs")
    p.add_argument("package", nargs="?")
    p.add_argument("--list", action="store_true")
    a = p.parse_args()
    chip = CHIPS[a.device]
    module = define.load(a.device)
    path = define.own(module, parts.NAME)
    listed = parts.load(path)
    if not a.package:
        subprocess.run([os.path.join(TOP, "soc", "build.sh"), chip, "all"], check=True)
        a.package = os.path.join(os.environ.get("WORK") or os.path.join(TOP, "out", chip), "pkg")

    package = read_package(a.package)
    missing = {"boot.sd", "coda980.bin", "licenses/GPL-2.0", "licenses/BSD-3-Clause"} - set(package)
    if missing:
        fail("%s has no %s" % (a.package, " ".join(sorted(missing))))
    modules = {n.removeprefix("lib/modules/"): d for n, d in package.items() if n.startswith("lib/modules/")}
    releases = {n.split("/")[0] for n in modules}
    if len(releases) != 1:
        fail("%s has modules of %d kernels" % (a.package, len(releases)))
    if package["coda980.bin"] != build.read(os.path.join(TOP, listed[FIRMWARE]["file"])):
        fail("the package has another coda980.bin than firmware/")

    sums = {KERNEL: hashlib.sha256(package["boot.sd"]).hexdigest(), MODULES: parts.digest(modules),
            FIRMWARE: hashlib.sha256(package["coda980.bin"]).hexdigest()}
    if a.list:
        version, commit = "v" + releases.pop(), last_change("soc/common", "soc/build.sh", "soc/" + chip)
        for name, value in sums.items():
            listed[name] = {"version": version, "commit": commit, "repository": REPOSITORY, "file": listed[name]["file"], "sha256": value,
                            "note": "built from soc/%s there, by tools/kernel.py" % chip}
        parts.save(path, listed)
        print("new   %s, commit %s" % (version, commit))
    wrong = [name for name, value in sums.items() if value != listed[name]["sha256"]]
    if wrong:
        fail("not version %s, which parts.lock has: %s\nWith --list it takes the place of that one." % (listed[wrong[0]]["version"], " and ".join(wrong)))

    shutil.rmtree(os.path.join(a.inputs, "modules"), ignore_errors=True)
    for name, data in {"boot.sd": package["boot.sd"], LICENCES: licences(module, package), **{"modules/" + n: d for n, d in modules.items()}}.items():
        name = os.path.join(a.inputs, name)
        os.makedirs(os.path.dirname(name), exist_ok=True)
        with open(name, "wb") as f:
            f.write(data)
    print("ok    boot.sd, modules/ and %s are in %s" % (LICENCES, a.inputs))


if __name__ == "__main__":
    main()
