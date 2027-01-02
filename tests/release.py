#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""tools/release.py, and the two commands in BUILDING.md that everybody can use, with a key for tests and small files in place of the real ones."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(TOP, "lib")]
import fat16  # noqa: E402
import rockchip  # noqa: E402

V = "0.1.0-rc.9"
LIST = "gluur-%s.sha256" % V
IMAGE = "gluur-nanokvm-%s.img" % V
with open(os.path.join(TOP, "firmware/sg2002/fip.bin"), "rb") as f:
    BOOT_LOADER = f.read()


def image(manifest="version: %s\nlogin key: none\n" % V, fip=BOOT_LOADER, **more):
    files = [("fip.bin", fip), ("uEnv.txt", b"x\n\0"), ("ver", b"x\n"), ("manifest.txt", manifest.encode())] + list(more.items())
    return bytes(512) + fat16.make(65535, "boot", files)[0]


with open(os.path.join(TOP, "firmware/rv1106/rv1106_ddr_924MHz_v1.16.bin"), "rb") as f:
    MEMORY = f.read()


def rockchip_image(manifest="version: %s\nlogin key: none\n" % V, memory=MEMORY, **more):
    files = [("uenv.txt", b"x\n"), ("ver", b"x\n"), ("manifest.txt", manifest.encode()), (".metadata_never_index", b""), (".fseventsd/no_log", b"")] + list(more.items())
    begin = bytes(rockchip.START) + rockchip.first_stage(memory, b"spl")
    return begin + bytes((16 << 20) - len(begin)) + fat16.make(32768, "boot", files)[0]


class Release(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="release.")
        self.addCleanup(shutil.rmtree, self.work)
        self.folder = os.path.join(self.work, "files")
        os.mkdir(self.folder)
        for name in "right", "other":
            self.call("openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-384", "-out", self.work + "/" + name)
            self.call("openssl", "pkey", "-in", self.work + "/" + name, "-pubout", "-out", self.work + "/" + name + ".pub")
        for device in "nanokvm", "nanokvm-lite":
            self.put("gluur-%s-%s.img" % (device, V), image())
            self.put("gluur-%s-%s.update" % (device, V), device.encode() * 99)
        for device in "jetkvm", "luckfox-picokvm":
            self.put("gluur-%s-%s.img" % (device, V), rockchip_image())
            self.put("gluur-%s-%s.update" % (device, V), b"both" * 99)
        for chip in "rv1106", "sg200x":
            self.put("gluur-boot-%s-%s-source.tar.gz" % (chip, V), b"source")

    def call(self, *words, ok=True, cwd=None):
        r = subprocess.run(words, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(r.returncode == 0, ok, r.stdout)
        return r.stdout

    def put(self, name, data):
        with open(os.path.join(self.folder, name), "wb") as f:
            f.write(data)

    def tool(self, *words, says=None):
        out = self.call(sys.executable, os.path.join(TOP, "tools/release.py"), *words, ok=says is None)
        self.assertIn(says or "", out)

    def sign(self, key="right"):
        path = os.path.join(self.folder, LIST)
        self.call("openssl", "dgst", "-sha384", "-sign", self.work + "/" + key, "-out", path + ".sig", path)

    def by_hand(self, ok):
        """The commands of BUILDING.md, with the key for tests"""
        with open(os.path.join(TOP, "BUILDING.md")) as f:
            lines = [line.strip() for line in f if re.match(r" {4}(openssl dgst .*-verify|shasum )", line)]
        self.assertEqual(len(lines), 2)
        for line in lines:
            line = re.sub(r"\S+\.pem", self.work + "/right.pub", line).replace("VERSION", V)
            r = subprocess.run(line, shell=True, cwd=self.folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if r.returncode:
                return self.assertFalse(ok, line + r.stdout)
        self.assertTrue(ok, "a wrong file was not seen")

    def good(self):
        self.tool("list", self.folder, V)
        self.sign()
        self.tool("check", self.folder, self.work + "/right.pub")

    def test_good(self):
        self.good()
        self.by_hand(True)
        # A person has only one of the files.
        for name in os.listdir(self.folder):
            if name not in (IMAGE, LIST, LIST + ".sig"):
                os.remove(os.path.join(self.folder, name))
        self.by_hand(True)

    def test_wrong_after_signing(self):
        self.good()
        right = self.work + "/right.pub"
        self.tool("check", self.folder, self.work + "/other.pub", says="SIGNATURE IS WRONG")
        self.tool("check", self.folder, says="SIGNATURE IS WRONG")  # the real key
        whole = image()
        self.put(IMAGE, whole[:-1] + b"x")
        self.tool("check", self.folder, right, says="damaged or changed: " + IMAGE)
        self.by_hand(False)
        self.put(IMAGE, whole)
        self.put("one-more", b"x")
        self.tool("check", self.folder, right, says="not in the list: one-more")
        os.remove(self.folder + "/one-more")
        os.rename(self.folder + "/" + IMAGE, self.work + "/away")
        self.tool("check", self.folder, right, says="missing: " + IMAGE)
        os.rename(self.work + "/away", self.folder + "/" + IMAGE)
        self.tool("check", self.folder, right)
        # Somebody changes a file and the list. Only the key is missing.
        self.put(IMAGE, whole[:-1] + b"x")
        self.tool("list", self.folder, V)
        self.tool("check", self.folder, right, says="no signature")
        self.sign("other")
        self.tool("check", self.folder, right, says="SIGNATURE IS WRONG")
        self.by_hand(False)

    def test_wrong_files(self):
        self.tool("list", self.folder, V + "+1.gabcdef0", says="not the version of a release")
        self.tool("list", self.folder, "0.1.0", says="missing: ")
        for data, says in {
            image(authorized_keys=b"x"): "other files on the first partition",
            image(fip=b"CVBL01\n"): "another boot loader",
            image("version: 0.1.0\nlogin key: none\n"): "version: " + V,
            image("version: %s\nlogin key: SHA256:x\n" % V): "login key: none",
            image("version: %s\nlogin key: none\nPRIVATE IMAGE: do not release\n" % V): "PRIVATE IMAGE",
            image("version: %s\nlogin key: none\nNOT FROM THE LIST OF PARTS: this is no release\n" % V): "NOT FROM THE LIST",
        }.items():
            self.put(IMAGE, data)
            self.tool("list", self.folder, V, says=says)
        self.put(IMAGE, image())
        jetkvm = "gluur-jetkvm-%s.img" % V
        for data, says in {
            rockchip_image(authorized_keys=b"x"): "other files on the first partition",
            rockchip_image(memory=b"x" * 5000): "another boot loader",
            rockchip_image("version: %s\nlogin key: SHA256:x\n" % V): "login key: none",
            image(): "error",
            rockchip_image("version: %s\nlogin key: none\nmore\n" % V): "these must be the same",
        }.items():
            self.put(jetkvm, data)
            self.tool("list", self.folder, V, says=says)
        self.put(jetkvm, rockchip_image())
        self.put("gluur-nanokvm-%s.update" % V, b"")
        self.tool("list", self.folder, V, says="empty: ")
        os.remove(self.folder + "/gluur-nanokvm-%s.update" % V)
        self.tool("list", self.folder, V, says="missing: gluur-nanokvm-%s.update" % V)


if __name__ == "__main__":
    unittest.main()
