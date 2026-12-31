# SPDX-License-Identifier: BSD-3-Clause
"""Makes an image from its definition in images/DEVICE/image.py. See build-image.sh, and define.py for the definitions."""
import fnmatch
import hashlib
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checks  # noqa: E402
import define  # noqa: E402
import disk  # noqa: E402
import parts  # noqa: E402
from checks import fail  # noqa: E402
from system import System  # noqa: E402

USAGE = """usage: build-image.sh [--test] [--unlocked] INPUTS DEVICE [FOLDER]
       build-image.sh --list
       build-image.sh --inputs DEVICE"""


def read(path):
    with open(path, "rb") as f:
        return f.read()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def files_below(top):
    """Path below the folder -> content"""
    out = {}
    for folder, dirs, files in os.walk(top):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(folder, d)))
        for f in sorted(files):
            path = os.path.join(folder, f)
            if f == ".DS_Store" or f.startswith("._"):
                continue
            if os.path.islink(path) and not os.path.isfile(path):
                fail("link to nowhere: " + path)
            out[os.path.relpath(path, top)] = read(path)
    return out


def version(test=False, unlocked=False):
    """From the Git tag of this repository: 0.1.0, or 0.1.0+3.g1a2b3c4.dirty after it"""
    try:
        tag = subprocess.run(["git", "-C", define.TOP, "describe", "--tags", "--match", "v[0-9]*", "--dirty"],
                             check=True, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        fail("no version: this repository has no Git tag such as v0.1.0")
    # As in the server: commits after the tag come behind a +. With a - they would make 0.1.0 older than itself.
    tag, count, commit, dirty = re.fullmatch(r"(.*?)(?:-(\d+)-(g[0-9a-f]+))?(-dirty)?", tag).groups()
    if not re.fullmatch(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?", tag):
        fail("the Git tag %s is not a semantic version such as v0.1.0" % tag)
    extra = ([count, commit] if count else []) + (["dirty"] if dirty else []) + (["unlocked"] if unlocked else []) + (["test"] if test else [])
    return "+".join([tag[1:]] + ([".".join(extra)] if extra else []))



def date():
    """Of the last commit that can change an image, in seconds since 1970: texts and tests do not count, so they do not change the files."""
    paths = [".", ":(exclude)*.md", ":(exclude,glob)**/tests/**"]
    said = subprocess.run(["git", "-C", define.TOP, "log", "-1", "--format=%ct", "--", *paths], check=True, capture_output=True, text=True).stdout
    return int(said or 0)


class Build:
    """What assemble() gets. Everything is read and checked by then; assemble() fills `system` and the parts of the disk."""

    def __init__(self, module, inputs, slug, test=False, unlocked=False):
        self.image, self.slug, self.test = module.IMAGE, slug, test
        self.module = module          # the definition
        self.version = version(test, unlocked)  # 0.1.0-dev.7
        self.date = date()
        self.unlocked = unlocked
        self.system = System()        # the files of the system
        self.contents = {}            # for the parts of the disk
        self.said, self.warnings = [], []
        self._read_inputs(inputs)
        self._read_firmware()
        self._compare_with_list()
        self._read_options()
        self._read_modules()
        self._describe()

    # --- for assemble()

    def has(self, name):
        return name in self.inputs

    def input(self, name):
        """The content of an input, or path -> content of a folder"""
        return self.inputs[name] if name in self.inputs else fail("missing in the inputs: " + name)

    def own(self, name):
        """A file of the definition"""
        return read(define.own(self.module, name))

    def firmware(self, name):
        """A file of firmware/CHIP that has no `to`"""
        return self.blobs[name]

    def check_module(self, name, data):
        checks.module(name, data, self.image.processor, self.release)

    def licence(self, name):
        """A licence text of firmware/CHIP"""
        return read(os.path.join(define.TOP, "firmware", self.image.chip, name))

    def fail(self, text):
        fail(text)

    def add_modules(self, to="/lib/modules"):
        for name, data in self.modules.items():
            self.system.add("%s/%s/%s" % (to, self.release, name), data)

    def put(self, part, data):
        """Fills a Raw."""
        self.contents[part] = data

    def file(self, part, name, data):
        """The next file of a Fat"""
        self.contents.setdefault(part, []).append((name, data))

    # --- the common part

    def _read_inputs(self, folder):
        if not os.path.isdir(folder):
            fail("no folder " + folder)
        self.inputs, self.sums = {}, {}
        known = {define.PRIVATE} | set(define.OPTIONS)
        present = [os.path.relpath(os.path.join(at, f), folder) for at, _, files in os.walk(folder) for f in files
                   if f != ".DS_Store" and not f.startswith("._")]
        for i in self.image.inputs:
            path = os.path.join(folder, i.name)
            if i.folder:
                found = files_below(path)
                known.update(os.path.join(i.name, f) for f in found)
                if found:
                    self.inputs[i.name] = found
                    self.sums.update((i.name + "/" + f, sha256(data)) for f, data in found.items())
                elif i.required:
                    fail("missing in the inputs: %s/" % i.name)
                continue
            name = i.name
            if "*" in name:
                matches = [p for p in present if fnmatch.fnmatchcase(p, name)]
                if len(matches) > 1 or i.required and not matches:
                    fail("there must be one %s in the inputs, found %d" % (name, len(matches)))
                name = matches[0] if matches else name
            known.add(name)
            data = self._file(folder, name, i.required)
            if data is None:
                continue
            if i.limit and len(data) > i.limit:
                fail("%s has %d bytes, at most %d are possible" % (name, len(data), i.limit))
            if i.starts and data[i.at:i.at + len(i.starts)] != i.starts and not (self.test and i.stand_in):
                fail("%s is not %s" % (name, i.kind))
            if i.program:
                checks.program(name, data, self.image.processor, i.static)
            self.inputs[i.name] = data
        for name in sorted(define.OPTIONS):
            if name in present and name not in self.image.options:
                fail("%s is not possible for this image" % name)
            self.inputs[name] = self._file(folder, name, False) or b""
        self.private = bool(self._file(folder, define.PRIVATE, False))
        unknown = sorted(set(present) - known)
        if unknown:
            fail("not known in the inputs: " + ", ".join(unknown[:5]))

    def _file(self, folder, name, required):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            return fail("missing in the inputs: " + name) if required else None
        data = read(path)
        if not data:
            fail("empty: " + name)
        self.sums[name] = sha256(data)
        return data

    def _read_firmware(self):
        """Takes the files from firmware/CHIP, if they are as in SHA256SUMS. Files in the inputs win."""
        top = os.path.join(define.TOP, "firmware", self.image.chip)
        self.blobs, self.installed, self.from_here = {}, [], set()
        if not self.image.firmware:
            return
        listed = {name: value for value, name in (line.split(None, 1) for line in read(os.path.join(top, "SHA256SUMS")).decode().splitlines())}
        for f in self.image.firmware:
            path = os.path.join(top, f.name)
            single = os.path.isfile(path)
            found = {os.path.basename(f.name): read(path)} if single else files_below(path)
            names = {n: f.name if single else f.name + "/" + n for n in found}
            if any(sha256(data) != listed.get(names[n]) for n, data in found.items()) or \
                    not single and sum(name.startswith(f.name + "/") for name in listed) != len(found):
                fail("firmware/%s/%s is not as in SHA256SUMS" % (self.image.chip, f.name))
            for name in f.inputs:
                if name in self.inputs:
                    more = self.inputs[name]
                    more = more if isinstance(more, dict) else {os.path.basename(name): more}
                    found.update(more)
                    names = {n: v for n, v in names.items() if n not in more}
            own = {"firmware/%s/%s" % (self.image.chip, name): sha256(found[n]) for n, name in names.items()}
            self.from_here.update(set(own) - set(self.sums))
            self.sums.update(own)
            if f.to:
                self.installed += [(f.to + "/" + n, found[n]) for n in sorted(found)]
            else:
                self.blobs[f.name] = found[os.path.basename(f.name)] if single else found

    def _compare_with_list(self):
        """Only the listed versions, if there is a list. Options such as keys are not parts."""
        listed = parts.load(define.own(self.module, parts.NAME))
        self.parts = []
        self.boot_parts = []
        if not listed:
            return
        ignore = set(define.OPTIONS) | {define.PRIVATE} | self.from_here
        if self.test:
            ignore |= {i.name for i in self.image.inputs if i.stand_in}
        wrong = {n: text for n, text in parts.differences(listed, self.sums, ignore).items() if not (n in listed and listed[n]["file"] in ignore)}
        if wrong and not self.unlocked:
            fail("not as in %s:\n  %s\nSee tools/parts.py. --unlocked builds it all the same, but not as a release." % (
                os.path.relpath(define.own(self.module, parts.NAME), define.TOP), "\n  ".join(wrong.values())))
        self.parts = ["", "parts:"] + parts.describe(listed, wrong)
        # The lines of the boot loader are not in the manifest inside the system.
        self.boot_parts = ["  %s: " % n for n, part in listed.items() if self._boot(part.get("file", ""))]
        self.parts += ["  NOT IN THE LIST: " + n for n in wrong if n not in listed]

    def _read_options(self):
        self.usb_id = self.inputs["usb-id"].decode().strip().lower()
        if self.usb_id:
            checks.usb_number(self.usb_id, self.private, self.version)
        self.keys = self.inputs["authorized_keys"]
        self.key_texts = checks.public_keys(self.keys) if self.keys else []
        self.flags = self.inputs["flags"].decode().split()
        for flag in self.flags:
            if flag not in self.image.flags:
                fail("unknown flag %s; known: %s" % (flag, " ".join(self.image.flags)))

    def _read_modules(self):
        """The input `modules` has one folder, with the name of the kernel release."""
        self.release, self.modules = "", {}
        if "modules" not in self.inputs:
            return
        found = self.inputs["modules"]
        releases = sorted({name.split("/")[0] for name in found})
        if len(releases) != 1:
            fail("modules/ must have one kernel release, found " + ", ".join(releases))
        self.release = releases[0]
        self.modules = {name.split("/", 1)[1]: data for name, data in found.items()}
        for name, data in self.modules.items():
            if name.endswith(".ko"):
                checks.module(name, data, self.image.processor, self.release)
        for name in self.image.modules:
            if name not in {os.path.basename(m) for m in self.modules}:
                fail("missing in modules/: " + name)

    def _describe(self):
        date_line = time.strftime("date: %Y-%m-%d %H:%M:%S UTC", time.gmtime(self.date))
        text = [self.image.title, "for: " + ", ".join(self.image.boards), "version: " + self.version, date_line]
        text += ["kernel: " + self.release] if self.release else []
        text += ["TEST ONLY: made with stand-ins, does not start a board"] if self.test else []
        text += ["PRIVATE IMAGE: do not release"] if self.private else []
        text += ["NOT FROM THE LIST OF PARTS: this is no release"] if self.unlocked else []
        text += ["USB number: " + (self.usb_id or "that of the server")] if "usb-id" in self.image.options else []
        text += ["flags: " + (" ".join(self.flags) or "none")] if "flags" in self.image.options else []
        if "authorized_keys" in self.image.options:
            text += ["login key: " + k for k in self.key_texts] or ["login key: none"]
        text += [""] + list(self.image.notes) if self.image.notes else []
        text += self.parts
        sums = ["%s  %s" % (v, k) for k, v in sorted(self.sums.items())]
        self.manifest = ("\n".join(text + ["", "sha256 of the inputs:"] + sums) + "\n").encode()
        # Inside the system: no date and no boot loader, so a new boot file does not change the system.
        inner = [line for line in text if line != date_line and not line.startswith(tuple(self.boot_parts))]
        inner += ["", "sha256 of the inputs:"] + [line for line, (k, _) in zip(sums, sorted(self.sums.items())) if not self._boot(k)]
        self.system_manifest = ("\n".join(inner) + "\n").encode()
        self.system_id = "gluur-" + hashlib.sha256(self.system_manifest + b"layout %d" % self.image.layout).hexdigest()[:12]
        # The same inputs give the same image, so its numbers come from the inputs.
        self.identity = hashlib.sha256(self.manifest + b"layout %d" % self.image.layout).digest()
        self.id = "gluur-" + self.identity.hex()[:12]

    def _boot(self, key):
        """Is this input, or the firmware file of that name, a boot loader file?"""
        return any(key == name or key.endswith("/" + name) for name in self.image.boot)


def make(module, slug, inputs, folder, test=False, unlocked=False):
    b = Build(module, inputs, slug, test, unlocked)
    # First what the system starts from, then the firmware, then the rest.
    if hasattr(module, "prepare"):
        module.prepare(b)
    for path, data in b.installed:
        b.system.add(path, data)
    module.assemble(b)
    checks.no_secrets(b.system)
    output = os.path.normpath(os.path.join(folder, "gluur-%s-%s.img" % (slug, b.version)))
    total, free = disk.write(output, b.image.disk, b.contents, b.system, b.identity)
    made = {output: total}
    for part in b.image.update:
        path = "%s.%s" % (output[:-len(".img")], part)
        with open(path, "wb") as f:
            f.write(b.contents[part])
        made[path] = sha256(b.contents[part])
    for path, value in made.items():
        with open(path + ".sha256", "w") as f:
            f.write("%s  %s\n" % (value, os.path.basename(path)))
    with open(output + ".manifest.txt", "wb") as f:
        f.write(b.manifest)
    for path, value in made.items():
        print("%s  %s" % (value, path))
    print(", ".join([b.id] + (["kernel " + b.release] if b.release else []) + b.said + ["%d MB" % (os.path.getsize(output) >> 20)]))
    for name, room in free.items():
        print("%s: %d KB free" % (name, room >> 10))
    for flag in b.flags:
        print("flag %s: %s" % (flag, b.image.flags[flag]))
    for w in b.warnings + ([b.image.warning] if b.image.warning else []):
        print("WARNING: " + w)
    if b.private:
        print("WARNING: PRIVATE IMAGE, do not release it" + (" (USB number %s)" % b.usb_id if b.usb_id else ""))
    if unlocked:
        print("WARNING: NOT FROM THE LIST OF PARTS, this is no release")
    if test:
        print("WARNING: TEST ONLY, does not start a board")
    if b.key_texts:
        print("*" * 72 + "\nANYONE WITH ONE OF THESE KEYS CAN LOG IN AS ROOT ON EVERY DEVICE\nSTARTED FROM THIS IMAGE. Do not publish it.")
        print("\n".join("  " + k for k in b.key_texts) + "\n" + "*" * 72)
    return output


def main():
    args = sys.argv[1:]
    try:
        if args == ["--list"]:
            for slug in define.slugs():
                print("%-14s %s" % (slug, ", ".join(define.load(slug).IMAGE.boards)))
        elif len(args) == 2 and args[0] == "--inputs":
            image = define.load(args[1]).IMAGE
            for i in image.inputs:
                print("%-24s %s%s" % (i.name + ("/" if i.folder else ""), "" if i.required else "optional: ", i.about))
            for name in image.options:
                print("%-24s optional: %s" % (name, define.OPTIONS[name]))
            print("%-24s optional, any text: this image is never released" % define.PRIVATE)
        else:
            test, unlocked = "--test" in args, "--unlocked" in args
            args = [a for a in args if a not in ("--test", "--unlocked")]
            if len(args) not in (2, 3) or any(a.startswith("-") for a in args):
                sys.exit(USAGE)
            make(define.load(args[1]), args[1], args[0], args[2] if len(args) == 3 else os.path.join(define.TOP, "out"), test, unlocked)
    except (define.Wrong, parts.Wrong) as e:
        fail(str(e))


if __name__ == "__main__":
    main()
