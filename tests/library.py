#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""The shared library and all definitions. Needs no inputs: tests/library.py"""
import dataclasses
import hashlib
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import build  # noqa: E402
import cpio  # noqa: E402
import define  # noqa: E402
import fat16  # noqa: E402
import rockchip  # noqa: E402
from system import System  # noqa: E402

ELF = b"\x7fELF\x02\x01".ljust(16, b"\0") + struct.pack("<HH", 2, 183) + bytes(100)


class Definitions(unittest.TestCase):
    def test_each(self):
        self.assertTrue(define.slugs())
        for slug in define.slugs():
            with self.subTest(slug):
                module = define.load(slug)
                self.assertTrue(callable(module.assemble))
                text = open(os.path.join(module.HERE, "README.md")).read()
                for i in module.IMAGE.inputs:
                    self.assertIn("`" + i.name, text, "not in the README")
                self.assertIn("`%s`" % slug, open(os.path.join(define.TOP, "README.md")).read())

    def test_firmware_is_listed(self):
        """Every file has a checksum, and every checksum a file. Each chip has a definition and is in the README."""
        top = os.path.join(define.TOP, "firmware")
        chips = {define.load(s).IMAGE.chip for s in define.slugs()}
        for chip in sorted(d for d in os.listdir(top) if os.path.isdir(os.path.join(top, d))):
            self.assertIn(chip, chips)
            found = build.files_below(os.path.join(top, chip))
            lines = found.pop("SHA256SUMS").decode().splitlines()
            listed = {name: value for value, name in (line.split(None, 1) for line in lines)}
            self.assertEqual(listed, {n: hashlib.sha256(d).hexdigest() for n, d in found.items() if not n.startswith("LICENSE")})

    def test_mistakes(self):
        example = define.load("example", HERE).IMAGE
        raw, fat = example.disk
        for text, change in {
            "overlap": {"disk": (raw, dataclasses.replace(fat, start=define.MB))},
            "first sector": {"disk": (dataclasses.replace(raw, start=0), fat)},
            "partition numbers": {"disk": (raw, fat, dataclasses.replace(fat, name="two", start=64 * define.MB))},
            "at a sector": {"disk": (dataclasses.replace(raw, size=1000), fat)},
            "no description": {"inputs": (define.Input("x", ""),)},
            "is an option": {"inputs": (define.Input("usb-id", "x"),)},
            "unknown option": {"options": ("x",)},
            "no firmware/": {"firmware": (define.Firmware("x"),)},
        }.items():
            with self.assertRaisesRegex(define.Wrong, text):
                define.check("example", dataclasses.replace(example, **change))
        for slug in "none", "../example", "Example":
            with self.assertRaises(define.Wrong):
                define.load(slug, HERE)


class Example(unittest.TestCase):
    """The definition in tests/example, from start to end"""

    def make(self, change=None, test=False):
        with tempfile.TemporaryDirectory() as work:
            os.makedirs(work + "/in/server")
            for name, data in {"boot.bin": b"BOOT" + bytes(5000), "server/gluur": ELF, **(change or {})}.items():
                if data is not None:
                    with open("%s/in/%s" % (work, name), "wb") as f:
                        f.write(data)
            with redirect_stdout(io.StringIO()):
                try:
                    path = build.make(define.load("example", HERE), "example", work + "/in", work + "/out", test)
                finally:
                    left = os.listdir(work + "/out") if os.path.isdir(work + "/out") else []
                    self.assertFalse(change and left, "left a file")
            with open(path, "rb") as f:
                return os.path.basename(path), f.read()

    def test_good(self):
        name, data = self.make()
        self.assertEqual(name, "gluur-example-%s.img" % build.version())
        self.assertEqual(data[32 << 10:][:5004], b"BOOT" + bytes(5000))
        self.assertEqual(struct.unpack_from("<BII", data, 446 + 4)[0], 0x0e)
        self.assertEqual(struct.unpack_from("<II", data, 446 + 8), (4096, 32768))
        files = fat16.read(data[2 << 20:])
        self.assertEqual(files["gluur"], ELF)
        self.assertIn(b"No real board", files["manifest.txt"])
        self.assertEqual(self.make()[1], data, "not the same image twice")
        self.assertRegex(self.make(test=True)[0], r"\+(.*\.)?test\.img$")

    def test_refused(self):
        for text, change in {
            "missing in the inputs: boot.bin": {"boot.bin": None},
            "empty: boot.bin": {"boot.bin": b""},
            "boot.bin is not a boot loader": {"boot.bin": b"other"},
            "at most 65536": {"boot.bin": b"BOOT" + bytes(65536)},
            "server/gluur is not a program for arm64": {"server/gluur": ELF.replace(b"\xb7\0", b"\xf3\0")},
            "not known in the inputs: tpyo": {"tpyo": b"x"},
            "usb-id is not possible": {"usb-id": b"1234:abcd"},
        }.items():
            with self.assertRaisesRegex(SystemExit, text):
                self.make(change)


class Version(unittest.TestCase):
    def test_from_the_tag(self):
        with tempfile.TemporaryDirectory() as work:
            def git(*args):
                subprocess.run(["git", "-C", work, "-c", "user.name=test", "-c", "user.email=test@localhost", "-c", "commit.gpgsign=false",
                                "-c", "tag.gpgsign=false", *args], check=True, stdout=subprocess.DEVNULL)

            def write(text):
                with open(work + "/file", "w") as f:
                    f.write(text)
            top, define.TOP = define.TOP, work
            try:
                git("init", "-q")
                git("commit", "-q", "--allow-empty", "-m", "test")
                git("tag", "v0.0.1-dev.2")
                self.assertEqual(build.version(), "0.0.1-dev.2")
                write("a")
                git("add", "file")
                self.assertEqual(build.version(), "0.0.1-dev.2+dirty")
                git("commit", "-q", "-m", "test")
                self.assertRegex(build.version(), r"^0\.0\.1-dev\.2\+1\.g[0-9a-f]+$")
                write("b")
                self.assertRegex(build.version(test=True), r"^0\.0\.1-dev\.2\+1\.g[0-9a-f]+\.dirty\.test$")
            finally:
                define.TOP = top


class Formats(unittest.TestCase):
    def test_cpio(self):
        system = System()
        system.add("/a/b", b"content", 0o755)
        self.assertEqual(cpio.read(cpio.write(system)), {"a": b"", "a/b": b"content"})

    def test_fat(self):
        files = [("one", b"1" * 5000), ("two.txt", b""), ("three.bin", b"3")]
        self.assertEqual(fat16.read(fat16.make(32768, "TEST", files)[0]), dict(files))

    def test_first_stage(self):
        data = rockchip.first_stage(b"a" * 3000, b"b" * 100)
        self.assertEqual((data[:4], len(data)), (b"RKNS", 2048 + 4096 + 2048))
        self.assertEqual(data[1536:1568], hashlib.sha256(data[:1536]).digest())
        self.assertEqual(data[120 + 88 + 24:][:32], hashlib.sha256((b"b" * 100).ljust(2048, b"\0")).digest())


if __name__ == "__main__":
    unittest.main()
