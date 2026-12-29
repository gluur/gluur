#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""An image from good inputs, the same one twice, and inputs that must not become one.

    tests/inputs.py INPUTS DEVICE     (complete inputs; copied, not changed. --test is used)

Most cases come from the definition. images/DEVICE/tests/wrong.py can add more: WRONG = [(words of the message, change)], and
RIGHT = [(name, change)] for inputs that must be accepted. change(folder) gets a copy of the inputs. Files there are links: use the helpers `put` and `remove`, never write in place.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import define  # noqa: E402
import parts  # noqa: E402


def remove(folder, name):
    path = os.path.join(folder, name)
    shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)


def put(folder, name, data):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.lexists(path):
        os.remove(path)
    with open(path, "wb") as f:
        f.write(data)


def get(folder, name):
    with open(os.path.join(folder, name), "rb") as f:
        return f.read()


def cases(image, folder):
    """From the definition: (words, change)"""
    for i in image.inputs:
        here = os.path.exists(os.path.join(folder, i.name))
        if i.required:
            if "*" in i.name:
                one = next(f for f in os.listdir(folder) if define.re.fullmatch(i.name.replace(".", r"\.").replace("*", ".*"), f))
                yield "there must be one " + i.name, lambda d, one=one: remove(d, one)
                yield "found 2", lambda d, one=one, i=i: put(d, i.name.replace("*", "second"), b"x")
            else:
                yield "missing in the inputs: " + i.name, lambda d, i=i: remove(d, i.name)
        if not here or "*" in i.name or i.folder:
            continue
        yield "empty: " + i.name, lambda d, i=i: put(d, i.name, b"")
        if i.starts and not i.stand_in:
            yield "%s is not %s" % (i.name, i.kind), lambda d, i=i: put(d, i.name, bytes(1000))
        if i.limit:
            yield "%s has %d bytes" % (i.name, i.limit + 1), lambda d, i=i: put(d, i.name, bytes(i.limit + 1))
        if i.program:
            yield i.name + " is not a program for", lambda d, i=i: put(d, i.name, b"#!/bin/sh\n" * 10)
    yield "not known in the inputs: tpyo", lambda d: put(d, "tpyo", b"x")
    for option in define.OPTIONS:
        if option not in image.options:
            yield option + " is not possible", lambda d, option=option: put(d, option, b"x")
    if "usb-id" in image.options:
        def number(d, text):
            if os.path.exists(os.path.join(d, define.PRIVATE)):
                remove(d, define.PRIVATE)
            put(d, "usb-id", text)
        yield "must be like", lambda d: number(d, b"1234")
        for text in b"1209:0001", b"1209:0010":
            yield "may not be in a released image", lambda d, text=text: number(d, text)
    if "flags" in image.options:
        yield "unknown flag", lambda d: put(d, "flags", b"no-such-flag")
    if "authorized_keys" in image.options:
        yield "not a public key", lambda d: put(d, "authorized_keys", b"hello")
        yield "holds a PRIVATE key", lambda d: put(d, "authorized_keys", b"-----BEGIN OPENSSH PRIVATE KEY-----\n")
    modules = os.path.join(folder, "modules")
    if os.path.isdir(modules):
        release, = os.listdir(modules)
        some = next(os.path.relpath(os.path.join(at, f), folder) for at, _, files in os.walk(modules) for f in files if f.endswith(".ko"))
        yield "one kernel release", lambda d: put(d, "modules/other/x", b"x")
        yield "is for kernel", lambda d: os.rename(d + "/modules/" + release, d + "/modules/0.0.0-other")
        yield "not a %s module" % image.processor, lambda d: put(d, some, b"x" * 100)
        for name in image.modules:
            def without(d, name=name):
                for at, _, files in os.walk(d + "/modules"):
                    if name in files:
                        os.remove(os.path.join(at, name))
            yield "missing in modules/: " + name, without


def list_cases(module, folder):
    """Good inputs in other versions than the list says. Only possible if INPUTS has all files of the list; stand-ins are not compared."""
    listed = parts.load(define.own(module, parts.NAME))
    for name, part in listed.items():
        file = part["file"]
        if file.startswith("firmware/"):
            other = os.path.basename(file)
            for i in module.IMAGE.inputs:
                if i.name == other:
                    yield other + " is not in the list", lambda d, i=i: put(d, i.name, i.starts + b"another version")
        elif file.endswith("/"):
            def one_more(d, file=file):
                inside = [n + "/" for n in os.listdir(d + "/" + file) if os.path.isdir(d + "/" + file + n)]
                put(d, file + (inside or [""])[0] + "one-more", b"x")
            yield "%s is not version %s" % (file, part["version"]), one_more
        elif not any(i.name == file and i.stand_in for i in module.IMAGE.inputs):
            def longer(d, file=file):
                one = next(f for f in os.listdir(os.path.join(d, os.path.dirname(file)) or d) if define.re.fullmatch(os.path.basename(file).replace(".", r"\.").replace("*", ".*"), f))
                one = os.path.join(os.path.dirname(file), one)
                put(d, one, get(d, one) + b"x")
            yield "%s is not version %s" % (file, part["version"]), longer


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    inputs, slug = sys.argv[1:]
    module = define.load(slug)
    more = define.own(module, "tests/wrong.py")
    failed = []
    with tempfile.TemporaryDirectory(prefix="inputs.") as work:
        good = work + "/good"
        shutil.copytree(inputs, good)
        # (words, change, more options). None in place of the words: it must be accepted.
        listed = [(w, c, ["--unlocked"]) for w, c in cases(module.IMAGE, good)]
        if os.path.exists(more):
            spec = importlib.util.spec_from_file_location("wrong", more)
            wrong = importlib.util.module_from_spec(spec)
            wrong.put, wrong.remove, wrong.get = put, remove, get
            spec.loader.exec_module(wrong)
            listed += [(w, c, ["--unlocked"]) for w, c in wrong.WRONG]
            listed += [(None, c, ["--unlocked"]) for _, c in getattr(wrong, "RIGHT", [])]

        def run(folder, out, more):
            return subprocess.run([define.TOP + "/build-image.sh", "--test", *more, folder, slug, out], text=True, capture_output=True)

        # As the list says, or not: then the cases of the list cannot be tried.
        first = run(good, work + "/listed", [])
        have_all = os.path.exists(define.own(module, parts.NAME)) and first.returncode == 0
        if have_all:
            listed += [(w, c, []) for w, c in list_cases(module, good)]
            listed.append((None, lambda d: put(d, "usb-id", b"1234:abcd") if "usb-id" in module.IMAGE.options else None, []))
        elif "not as in " in first.stderr:
            print("note  INPUTS has other files than %s, so the cases of the list are left out" % parts.NAME)
        elif first.returncode:
            sys.exit("FAIL: the good inputs: " + first.stderr)

        def one(job):
            number, (words, change, more) = job
            folder, out = "%s/%d" % (work, number), "%s/%d.out" % (work, number)
            shutil.copytree(good, folder, copy_function=os.link)
            change(folder)
            r = run(folder, out, more)
            if words is None:
                if r.returncode:
                    failed.append("refused, but it is good: " + r.stderr[-300:])
                shutil.rmtree(out, True)
            elif r.returncode == 0:
                failed.append("accepted, should say: " + words)
            elif words not in r.stderr:
                failed.append("should say %r: %s" % (words, r.stderr[-300:]))
            elif os.path.isdir(out) and os.listdir(out):
                failed.append("left an image: " + words)
            shutil.rmtree(folder)

        with ThreadPoolExecutor(4) as pool:
            twice = [pool.submit(run, good, "%s/same%d" % (work, n), ["--unlocked"]) for n in (1, 2)]
            list(pool.map(one, enumerate(listed)))
            sums = []
            for n, r in enumerate(twice, 1):
                if r.result().returncode:
                    sys.exit("FAIL: the good inputs: " + r.result().stderr)
                sums.append(r.result().stdout.split()[0])
        if sums[0] != sums[1]:
            failed.append("not the same image twice")
    if failed:
        sys.exit("FAIL: " + "\nFAIL: ".join(failed))
    right = sum(words is None for words, _, _ in listed)
    print("ok    %s: the same image twice, %d wrong inputs are refused, each with its reason, and %d others are accepted" % (slug, len(listed) - right, right))
    if have_all:
        print("ok    %s: other versions than the listed ones are refused" % slug)


if __name__ == "__main__":
    main()
