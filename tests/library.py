#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The shared library and all definitions. Needs no inputs: tests/library.py"""
import dataclasses
import hashlib
import importlib.util
import io
import os
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import build  # noqa: E402
import checks  # noqa: E402
import cpio  # noqa: E402
import define  # noqa: E402
import disk  # noqa: E402
import fat16  # noqa: E402
import parts  # noqa: E402
import rockchip  # noqa: E402
import squashfs  # noqa: E402
from system import System  # noqa: E402

ELF = b"\x7fELF\x02\x01".ljust(16, b"\0") + struct.pack("<HH", 2, 183) + bytes(100)


class Definitions(unittest.TestCase):
    def test_each(self):
        self.assertTrue(define.slugs())
        for slug in define.slugs():
            with self.subTest(slug):
                module = define.load(slug)
                self.assertTrue(callable(module.assemble))
                text = open(os.path.join(module.FOLDERS[-1], "README.md")).read()
                self.assertTrue(os.path.exists(os.path.join(module.HERE, "README.md")))
                for i in module.IMAGE.inputs:
                    self.assertIn("`" + i.name, text, "not in the README")
                self.assertIn("`%s`" % slug, open(os.path.join(define.TOP, "BUILDING.md")).read())

    def test_features(self):
        """The README has the same list as the file `features`, if there is one."""
        for slug in define.slugs():
            module = define.load(slug)
            here = module.HERE
            if os.path.exists(os.path.join(here, "features")):
                before = define.features(module.BASE) if module.BASE else {}
                now = define.features(module)
                listed = [text for name, text in now.items() if before.get(name) != text] + ["Not: " + text for name, text in before.items() if name not in now]
                text = build.read(os.path.join(here, "README.md")).decode().split("\n## Features\n\n")[1].split("\n\n")[0]
                self.assertEqual(text.splitlines(), ["- " + line for line in listed], slug)

    def test_parts_are_inputs(self):
        """Each file of parts.lock is an input or a firmware file, and each input that is needed has a part."""
        for slug in define.slugs():
            module = define.load(slug)
            listed = parts.load(define.own(module, parts.NAME))
            names = {i.name + ("/" if i.folder else ""): i.required for i in module.IMAGE.inputs}
            for name, part in listed.items():
                self.assertTrue(part["file"] in names or os.path.exists(os.path.join(define.TOP, part["file"])), (slug, name))
            if listed:
                self.assertEqual({n for n, required in names.items() if required} - {p["file"] for p in listed.values()}, set(), slug)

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

    def test_lite(self):
        """The image for the NanoKVM Lite is that of the Cube with a mark: the same inputs, disk and files."""
        cube, lite = define.load("nanokvm"), define.load("nanokvm-lite")
        self.assertEqual(dataclasses.replace(lite.IMAGE, boards=cube.IMAGE.boards), cube.IMAGE)
        for name in parts.NAME, "card/uEnv.txt", "card/README.txt", "card/gluur.toml.example":
            self.assertEqual(define.own(lite, name), os.path.join(cube.HERE, name))

        class Card:
            def __init__(self):
                self.system = System()

        b = Card()
        with unittest.mock.patch.object(lite.BASE, "assemble") as same:
            lite.assemble(b)
        same.assert_called_once_with(b, "none")
        self.assertEqual({n: d for n, (_, d) in b.system.items() if n.startswith("/etc/")}, {"/etc/gluur-board": b"nanokvm-lite\n"})

    def test_display(self):
        """The boot loader looks for the display, but not on the Lite."""
        common = define.load("nanokvm")
        script = build.read(define.own(common, "card/uEnv.txt"))
        for slug, name in {"nanokvm": b"auto", "nanokvm-lite": b"none"}.items():
            module = define.load(slug)
            card = unittest.mock.MagicMock(keys=b"", flags=[], version="1", date=1)
            card.own = lambda path, module=module: build.read(define.own(module, path))
            card.system.text.return_value = "\ngluur_usb_id=\n"
            with unittest.mock.patch.object(module.BASE or module, "server"), unittest.mock.patch.object(module.BASE or module, "video_encryption"):
                module.assemble(card)
            texts = [c.args[2] for c in card.file.call_args_list if c.args[1] == "uEnv.txt"]
            self.assertEqual(texts, [script.replace(b"\ngluur_screen=auto\n", b"\ngluur_screen=" + name + b"\n") + b"\0"])
            self.assertEqual(texts[0].count(b"gluur_screen=" + name), 1)

    def test_mistakes(self):
        example = define.load("example", HERE).IMAGE
        raw, fat = example.disk
        for text, change in {
            "overlap": {"disk": (raw, dataclasses.replace(fat, start=define.MB))},
            "first sector": {"disk": (dataclasses.replace(raw, start=0), fat)},
            "partition numbers": {"disk": (raw, fat, dataclasses.replace(fat, name="two", start=64 * define.MB))},
            "need one extended": {"disk": (raw, dataclasses.replace(fat, number=5))},
            "is not there": {"update": ("none",)},
            "at a sector": {"disk": (dataclasses.replace(raw, size=1000), fat)},
            "no description": {"inputs": (define.Input("x", ""),)},
            "is an option": {"inputs": (define.Input("usb-id", "x"),)},
            "unknown option": {"options": ("x",)},
            "no firmware/": {"firmware": (define.Firmware("x"),)},
        }.items():
            with self.assertRaisesRegex(define.Wrong, text):
                define.check("example", dataclasses.replace(example, **change))
        more = define.Extended("more", number=4, start=40 * define.MB, size=20 * define.MB)
        inside = define.Raw("inside", number=5, start=41 * define.MB, size=define.MB)
        define.check("example", dataclasses.replace(example, disk=(raw, fat, more, inside)))
        for text, change in {
            "is not inside of more": (more, dataclasses.replace(inside, start=70 * define.MB)),
            "inside is not inside": (more, dataclasses.replace(inside, start=40 * define.MB)),
            "follow each other": (more, inside, dataclasses.replace(inside, name="b", number=7, start=43 * define.MB)),
            "more and other overlap": (more, dataclasses.replace(inside, name="other", number=2, start=42 * define.MB), inside),
            "inside and b overlap": (more, inside, dataclasses.replace(inside, name="b", number=6, start=41 * define.MB + 512)),
        }.items():
            with self.assertRaisesRegex(define.Wrong, text):
                define.check("example", dataclasses.replace(example, disk=(raw, fat) + change))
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


class Inside(unittest.TestCase):
    """The manifest inside the system: a new boot file or a new date does not change it, a new kernel does."""

    def build(self, boot=b"BOOT" + bytes(50), release="6.1", date=1800000000):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, data in {"boot.bin": boot, "server/gluur": ELF, "modules/%s/extra.txt" % release: b"x"}.items():
            os.makedirs(os.path.dirname(os.path.join(folder.name, name)), exist_ok=True)
            with open(os.path.join(folder.name, name), "wb") as f:
                f.write(data)
        module = define.load("example", HERE)
        inputs = (define.Input("modules", "kernel modules", required=False, folder=True),)
        image = dataclasses.replace(module.IMAGE, boot=("boot.bin",), inputs=module.IMAGE.inputs + inputs)
        with unittest.mock.patch.object(module, "IMAGE", image), unittest.mock.patch.object(build, "date", return_value=date):
            return build.Build(module, folder.name, "example")

    def test_boot_file_and_date(self):
        a = self.build(boot=b"BOOT" + bytes(50), date=1800000000)
        b = self.build(boot=b"BOOT" + bytes([1]) * 50, date=1800000999)
        self.assertNotEqual(a.manifest, b.manifest)
        self.assertEqual(a.system_manifest, b.system_manifest)
        self.assertEqual(a.system_id, b.system_id)
        self.assertNotIn(b"boot.bin", a.system_manifest)
        self.assertNotIn(b"date: ", a.system_manifest)
        self.assertIn(b"date: ", a.manifest)

    def test_version_of_the_boot_loader(self):
        def listed(version):
            part = {"repository": "https://example.org/x", "file": "boot.bin", "sha256": hashlib.sha256(b"BOOT" + bytes(50)).hexdigest(), "version": version}
            return {"loader": part, "server": dict(part, file="server/gluur", sha256=hashlib.sha256(ELF).hexdigest(), version="v1"),
                    "extra": dict(part, file="modules/6.1/extra.txt", sha256=hashlib.sha256(b"x").hexdigest(), version="v1")}
        with unittest.mock.patch.object(build.parts, "load", return_value=listed("v1")):
            a = self.build()
        with unittest.mock.patch.object(build.parts, "load", return_value=listed("v2")):
            b = self.build()
        self.assertIn(b"  loader: v2", b.manifest)
        self.assertEqual(a.system_manifest, b.system_manifest)
        self.assertIn(b"  server: v1", a.system_manifest)

    def test_kernel(self):
        a = self.build(release="6.1")
        b = self.build(release="6.2")
        self.assertIn(b"kernel: 6.2", b.system_manifest)
        self.assertNotEqual(a.system_id, b.system_id)


class Parts(unittest.TestCase):
    """The list of parts, and tools/parts.py without a network"""
    INPUTS = {"boot.bin": b"BOOT" + bytes(500), "server/gluur": ELF + b"0.1.0-dev.3+2.g1234567 "}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = folder.name
        for name, data in self.INPUTS.items():
            self.put("in/" + name, data)
        self.put("new/example/image.py", build.read(os.path.join(HERE, "example", "image.py")))
        self.lock = self.work + "/new/example/parts.lock"
        self.write({n: hashlib.sha256(d).hexdigest() for n, d in self.INPUTS.items()})

    def put(self, name, data):
        os.makedirs(os.path.dirname(self.work + "/" + name), exist_ok=True)
        with open(self.work + "/" + name, "wb") as f:
            f.write(data)

    def write(self, sums, more=""):
        self.put("new/example/parts.lock", ("# Comment\n\n" + "".join(
            "[%s]\nversion = v0.1.0\nrepository = https://example.org/a/%s\nfile = %s\nsha256 = %s\n" % (n.split("/")[0], n.split("/")[0], n, v)
            for n, v in sums.items()) + more).encode())

    def make(self, **more):
        with redirect_stdout(io.StringIO()) as out:
            path = build.make(define.load("example", self.work + "/new"), "example", self.work + "/in", self.work + "/out", **more)
        with open(path + ".manifest.txt") as f:
            return os.path.basename(path), f.read(), out.getvalue()

    def test_as_listed(self):
        name, manifest, _ = self.make()
        self.assertNotIn("unlocked", name)
        self.assertIn("server: v0.1.0  https://example.org/a/server", manifest)

    def test_another_file(self):
        self.put("in/server/gluur", ELF + b"other")
        with self.assertRaisesRegex(SystemExit, "server/gluur is not version v0.1.0: expected [0-9a-f]{64}, found [0-9a-f]{64}"):
            self.make()
        self.assertFalse(os.path.exists(self.work + "/out"))
        name, manifest, said = self.make(unlocked=True)
        self.assertRegex(name, r"\+(.*\.)?unlocked\.img$")
        self.assertIn("server: NOT AS LISTED", manifest)
        self.assertIn("this is no release", manifest)
        self.assertIn("no release", said)

    def test_marked_also_if_the_same(self):
        self.assertIn("unlocked", self.make(unlocked=True)[0])

    def test_not_in_the_list(self):
        self.write({"boot.bin": hashlib.sha256(self.INPUTS["boot.bin"]).hexdigest()})
        with self.assertRaisesRegex(SystemExit, "server/gluur is not in the list"):
            self.make()

    def test_mistakes_in_the_list(self):
        good = "[x]\nversion = v1.0.0\nrepository = https://example.org/a/x\nfile = x\nsha256 = " + "0" * 64 + "\n"
        for text, more in {
            "has no version": "[x]\nfile = x\n",
            "unknown word: tpyo": good + "tpyo = 1\n",
            "is not a checksum": good.replace("0" * 64, "12"),
            "an archive needs": good + "unpack = lib\n",
            "must start with https": good + "download = http://example.org/x\n",
            "two parts with one file": good + good.replace("[x]", "[y]"),
            "already exists": good + good,
        }.items():
            self.write({}, more)
            with self.assertRaisesRegex(parts.Wrong, text):
                parts.load(self.lock)

    def test_folder(self):
        """As the note at the top of lib/parts.py says"""
        self.put("folder/b", b"2")
        self.put("folder/a/c", b"1")
        lines = "".join("%s  %s\n" % (hashlib.sha256(d).hexdigest(), n) for n, d in (("a/c", b"1"), ("b", b"2")))
        self.assertEqual(parts.digest(build.files_below(self.work + "/folder")), hashlib.sha256(lines.encode()).hexdigest())

    def test_tool(self):
        tool = importlib.util.module_from_spec(importlib.util.spec_from_file_location("tool", os.path.join(define.TOP, "tools", "parts.py")))
        tool.__spec__.loader.exec_module(tool)
        self.assertEqual(tool.newest(["v0.1.0-dev.9", "v0.1.0-dev.10", "nightly", "v0.0.9"]), "v0.1.0-dev.10")
        self.assertEqual(tool.newest(["v0.1.0-dev.10", "v0.1.0", "v0.1.0-rc.1"]), "v0.1.0")
        self.assertIsNone(tool.newest(["canary"]))
        self.put("in/server/gluur", ELF + b"0.1.0-dev.3+3.g7654321the")
        self.put("in/boot.bin", b"BOOT")
        repositories, listed = tool.Repositories(self.work, offline=True), parts.load(self.lock)
        self.assertEqual(repositories.state(listed["server"]), "cannot see it")

        def update(versions):
            with redirect_stdout(io.StringIO()):
                tool.update(self.lock, parts.load(self.lock), self.work + "/in", versions, repositories)
        before = build.read(self.lock)
        for text, versions in {"does not say its version": {}, "no part none": {"none": "v1.0.0"}, "says that it is v0.1.0-dev.3": {"boot.bin": "v1.0.0", "server": "v2.0.0"}}.items():
            with self.assertRaisesRegex(SystemExit, text):
                update(versions)
        self.assertEqual(build.read(self.lock), before)
        update({"boot.bin": "v1.0.0"})
        self.assertTrue(build.read(self.lock).startswith(b"# Comment\n\n[boot.bin]\nversion = v1.0.0\n"))
        self.assertEqual(parts.load(self.lock)["server"]["version"], "v0.1.0-dev.3+3.g7654321")
        self.make()

    def test_fetch(self):
        tool = importlib.util.module_from_spec(importlib.util.spec_from_file_location("tool", os.path.join(define.TOP, "tools", "parts.py")))
        tool.__spec__.loader.exec_module(tool)
        packed = io.BytesIO()
        with tarfile.open(fileobj=packed, mode="w:gz") as tar:
            for name in "lib/modules/5/a.ko", "other/b", "../lib/modules/c":
                m = tarfile.TarInfo(name)
                m.size = 1
                tar.addfile(m, io.BytesIO(b"x"))
        part = {"file": "modules/", "unpack": "lib/modules"}
        self.assertEqual(tool.content(part, packed.getvalue()), {"modules/5/a.ko": b"x"})
        listed = {"boot": {"file": "boot.bin", "version": "v1.0.0", "repository": "x", "sha256": hashlib.sha256(b"right").hexdigest(), "download": "https://example.org/x"}}
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(SystemExit, "another version"):
            tool.fetch_all(listed, self.work + "/in")


class UsbNumber(unittest.TestCase):
    def test_who_may_use_it(self):
        for text, private, version in (("1234:abcd", False, "1.0.0"), ("1209:0001", True, "1.0.0"), ("1209:0011", False, "1.0.0"),
                                       ("1d6b:0104", False, "0.1.0-rc.2"), ("1d6b:0104", False, "1.0.0")):
            checks.usb_number(text, private, version)
        for text, private, version, says in (("1209:0001", False, "0.1.0-rc.2", "for private tests"),
                                             ("0000:0001", True, "1.0.0", "like 1234:abcd")):
            with self.subTest(text, version=version), self.assertRaisesRegex(SystemExit, says):
                checks.usb_number(text, private, version)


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
        files = [("one", b"1" * 5000), ("two.txt", b""), ("three.bin", b"3"), ("uEnv.txt", b"4"), ("a long name.example", b"5")]
        self.assertEqual(fat16.read(fat16.make(32768, "TEST", files)[0]), dict(files))

    def test_a_folder_in_a_fat16_file_system(self):
        files = [("first.bin", b"1" * 5000), (".a_long_hidden_name", b""), (".folder/no_log", b""), (".folder/a longer name.txt", b"2" * 3000), ("last.txt", b"3")]
        self.assertEqual(fat16.read(fat16.make(32768, "TEST", files)[0]), dict(files))
        for name in "a/b/c", "a:b", "", "a/", "end.":
            with self.assertRaises(ValueError):
                fat16.make(32768, "TEST", [(name, b"")])

    def test_squashfs(self):
        """Read back. tests of the images mount it with Linux."""
        system = System()
        system.time = 1700000000
        for path, data in {"/empty": b"", "/small": b"x", "/zeros": bytes(300000), "/block": os.urandom(squashfs.BLOCK), "/more": os.urandom(squashfs.BLOCK + 7),
                           "/large": b"line\n" * 900000, "/same": b"x", "/a/b/c": b"deep", "/\u00e9": b"name"}.items():
            system.add(path, data, 0o640)
        for n in range(3000):
            system.add("/many/%d-%s" % (n, "n" * (n % 90)), b"%d" % (n % 700))
        system.folder("/nothing", 0o1777)
        system.link("/link", "../some/where")
        data = squashfs.make(system, system.time)
        found = squashfs.read(data)
        self.assertEqual(found.pop("/")[0] & 0o777, 0o755)
        self.assertEqual(found, dict(system))
        self.assertEqual((len(data) % 4096, squashfs.size(data[:96])), (0, len(data)))
        self.assertEqual(squashfs.make(system, system.time), data)

    def test_partitions(self):
        """All partitions of an image with logical ones, found as another program does it"""
        M = define.MB
        parts_of = (define.Fat("f", number=1, start=512, size=16 * M - 512, label="F"), define.Squash("system", number=2, start=16 * M, size=8 * M),
                    define.Extended("more", number=4, start=24 * M, size=100 * M), define.Raw("k", number=5, start=25 * M, size=4 * M),
                    define.Empty("k2", number=6, start=29 * M, size=4 * M, cleared=M), define.Empty("s2", number=7, start=40 * M, size=8 * M))
        system = System()
        system.add("/file", b"content")
        with tempfile.TemporaryDirectory() as work:
            _, free = disk.write(work + "/img", parts_of, {"k": b"kernel"}, system, bytes(32))
            data = build.read(work + "/img")
        self.assertEqual(len(data), 30 * M)
        self.assertEqual((data[25 * M:][:6], data[16 * M:][:4], sorted(free)), (b"kernel", b"hsqs", ["f", "system"]))
        found = {}

        def entries(at):
            self.assertEqual(data[at * 512 + 510:][:2], b"\x55\xaa")
            return [struct.unpack_from("<4xB3xII", data, at * 512 + 446 + 16 * n) for n in range(4)]
        for n, (kind, start, count) in enumerate(entries(0), 1):
            if kind:
                found[n] = start * 512, count * 512
        number, base = 5, found[4][0] // 512
        at = base
        while at:
            (_, start, count), (link, next_one, _), *rest = entries(at)
            self.assertFalse(any(any(r) for r in rest))
            found[number] = (at + start) * 512, count * 512
            number, at = number + 1, base + next_one if link else 0
        self.assertEqual(found, {p.number: (p.start, p.size) for p in parts_of})

    def test_first_stage(self):
        data = rockchip.first_stage(b"a" * 3000, b"b" * 100)
        self.assertEqual((data[:4], len(data)), (b"RKNS", 2048 + 4096 + 2048))
        self.assertEqual(data[1536:1568], hashlib.sha256(data[:1536]).digest())
        self.assertEqual(data[120 + 88 + 24:][:32], hashlib.sha256((b"b" * 100).ljust(2048, b"\0")).digest())
        # U-Boot's mkimage made the same bytes from these two programs
        data = rockchip.first_stage(b"\x11" * 3000, b"\x22" * 5000)
        self.assertEqual(hashlib.sha256(data).hexdigest(), "354dfcd9c41be4ce716745eb80f7fbcd8f160ba47940b69fe4b1a9a6ec388aca")
        for wrong in ((), (b"a",), (b"a", b""), (b"a", b"b", b"c")):
            self.assertRaises(ValueError, rockchip.first_stage, *wrong)


if __name__ == "__main__":
    unittest.main()
