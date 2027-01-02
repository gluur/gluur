#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""One list with the checksums of all files of a release, and its signature.

    tools/release.py list FOLDER VERSION      writes FOLDER/gluur-VERSION.sha256, after a look at every file
    tools/release.py check FOLDER [KEY]       signature and checksums, before publishing and again after a download

FOLDER has the files of the release and nothing else. For each device that is an image and an update, and for each chip the source of the
boot loader. The owner of the key signs the list, between the two:

    openssl dgst -sha384 -sign KEY -out FOLDER/gluur-VERSION.sha256.sig FOLDER/gluur-VERSION.sha256

KEY of `check` is keys/release.pub.pem, unless another one is named.
"""
import hashlib
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(TOP, "lib")]
import fat16  # noqa: E402
import rockchip  # noqa: E402

NANOKVM = "nanokvm", "nanokvm-lite"
SAME = "jetkvm", "luckfox-picokvm"    # one image with two names
DEVICES = NANOKVM + SAME
CHIPS = "rv1106", "sg200x"
KEY = os.path.join(TOP, "keys", "release.pub.pem")
BOOT = 512, (32 << 20) - 512    # the first partition of a NanoKVM
BOOT_RV1106 = 16 << 20, 16 << 20
MEMORY = "rv1106_ddr_924MHz_v1.16.bin"
NEVER = "TEST ONLY", "PRIVATE IMAGE", "NOT FROM THE LIST"


def fail(text):
    sys.exit("error: " + text)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while piece := f.read(1 << 20):
            h.update(piece)
    return h.hexdigest()


def wanted(version):
    return sorted(["gluur-%s-%s.%s" % (d, version, end) for d in DEVICES for end in ("img", "update")] + ["gluur-boot-%s-%s-source.tar.gz" % (c, version) for c in CHIPS])


def look(path, version):
    """An image that everybody may have"""
    name = os.path.basename(path)
    nanokvm = name in ["gluur-%s-%s.img" % (d, version) for d in NANOKVM]
    start, size = BOOT if nanokvm else BOOT_RV1106
    with open(path, "rb") as f:
        f.seek(start)
        files = fat16.read(f.read(size))
        f.seek(rockchip.START + rockchip.BLOCK)
        first = f.read(1 << 20)
    if set(files) != {"ver", "manifest.txt"} | ({"fip.bin", "uEnv.txt"} if nanokvm else {"uenv.txt", ".metadata_never_index", ".fseventsd/no_log"}):
        fail("%s: other files on the first partition: %s" % (name, " ".join(sorted(files))))
    # The other boot loader is made from source each time. Only its memory file is in this repository.
    with open(os.path.join(TOP, "firmware", *(("sg2002", "fip.bin") if nanokvm else ("rv1106", MEMORY))), "rb") as f:
        ours = f.read()
    if files["fip.bin"] != ours if nanokvm else not first.startswith(ours):
        fail(name + ": another boot loader than that of this repository")
    manifest = files["manifest.txt"].decode()
    for words in NEVER:
        if words in manifest:
            fail("%s: %s" % (name, words))
    for line in "version: " + version, "login key: none":
        if line not in manifest.splitlines():
            fail("%s: its manifest does not say \"%s\"" % (name, line))


def names(folder):
    return sorted(n for n in os.listdir(folder) if n != ".DS_Store")


def write(folder, version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?", version):
        fail("not the version of a release: " + version)
    name = "gluur-%s.sha256" % version
    found, want = [n for n in names(folder) if n not in (name, name + ".sig")], wanted(version)
    if found != want:
        fail("missing: %s; too much: %s" % (" ".join(sorted(set(want) - set(found))) or "none", " ".join(sorted(set(found) - set(want))) or "none"))
    for n in want:
        if not os.path.getsize(os.path.join(folder, n)):
            fail("empty: " + n)
        if n.endswith(".img"):
            look(os.path.join(folder, n), version)
    images = ["gluur-%s-%s.img" % (d, version) for d in SAME]
    if len({digest(os.path.join(folder, n)) for n in images}) != 1:
        fail("these must be the same: " + " ".join(images))
    text = "".join("%s  %s\n" % (digest(os.path.join(folder, n)), n) for n in want)
    if os.path.exists(os.path.join(folder, name + ".sig")):
        os.remove(os.path.join(folder, name + ".sig"))  # it is for an older list
    with open(os.path.join(folder, name), "w") as f:
        f.write(text)
    print(text + "%s has %d files. Now sign it." % (name, len(want)))


def check(folder, key=KEY):
    lists = [n for n in names(folder) if re.fullmatch(r"gluur-.*\.sha256", n)]
    if len(lists) != 1:
        fail("there must be one list of checksums, found %d" % len(lists))
    path = os.path.join(folder, lists[0])
    if not os.path.exists(path + ".sig"):
        fail("no signature: %s.sig" % lists[0])
    r = subprocess.run(["openssl", "dgst", "-sha384", "-verify", key, "-signature", path + ".sig", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode:
        fail("THE SIGNATURE IS WRONG. Do not use these files.")
    with open(path) as f:
        lines = dict(reversed(line.split(None, 1)) for line in f.read().splitlines())
    version = lists[0][len("gluur-"):-len(".sha256")]
    if sorted(lines) != wanted(version):
        fail("the list is not for all files of version " + version)
    more = set(names(folder)) - set(lines) - {lists[0], lists[0] + ".sig"}
    if more:
        fail("not in the list: " + " ".join(sorted(more)))
    for name, value in lines.items():
        if not os.path.exists(os.path.join(folder, name)):
            fail("missing: " + name)
        if digest(os.path.join(folder, name)) != value:
            fail("damaged or changed: " + name)
    print("ok: the signature and %d files of version %s" % (len(lines), version))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "list":
        write(*sys.argv[2:])
    elif len(sys.argv) in (3, 4) and sys.argv[1] == "check":
        check(*sys.argv[2:])
    else:
        sys.exit(__doc__)
