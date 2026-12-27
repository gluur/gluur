#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The list of parts of an image, images/DEVICE/parts.lock.

    tools/parts.py show DEVICE                         listed and newest version of each part
    tools/parts.py fetch DEVICE INPUTS                 gets the public parts, by checksum, into a folder
    tools/parts.py update DEVICE INPUTS [PART=VERSION ...]    writes the entries from the files in a folder

Repositories are looked up beside this one first (--local FOLDER for another place), then on the network (not with --offline).
`update` changes only parts whose file is another one. The version is needed, unless the file itself has it inside. If a part can be
downloaded, its new address comes from the new version, and the file there must be the one in INPUTS.
"""
import argparse
import fnmatch
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import build  # noqa: E402
import define  # noqa: E402
import parts  # noqa: E402


def fail(text):
    sys.exit("parts: " + text)


def git(*args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=10")
    try:
        r = subprocess.run(["git", *args], env=env, text=True, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def order(tag):
    """For sorting: v0.1.0-dev.9 < v0.1.0-dev.10 < v0.1.0"""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-(.+))?", tag)
    if not m:
        return None
    before = [(0, int(w), "") if w.isdigit() else (1, 0, w) for w in m.group(4).split(".")] if m.group(4) else [(2, 0, "")]
    return [int(n) for n in m.groups()[:3]], before


def newest(tags):
    return max((t for t in tags if order(t)), key=order, default=None)


class Repositories:
    def __init__(self, local, offline):
        self.local, self.offline = local, offline

    def clone(self, part):
        """The clone beside this repository, if it is one of the same repository"""
        owner, name = part["repository"].rstrip("/").split("/")[-2:]
        folder = os.path.join(self.local, name)
        if not os.path.exists(os.path.join(folder, ".git")):
            return None
        url = git("-C", folder, "remote", "get-url", "origin")
        if url is None:  # a clone without an origin: only ours are looked for
            return folder if owner == "gluur" else None
        return folder if url.removesuffix(".git").replace(":", "/").endswith("/%s/%s" % (owner, name)) else None

    def state(self, part):
        """What there is: text for `show`"""
        out = []
        folder = self.clone(part)
        if folder:
            tag = newest((git("-C", folder, "tag") or "").split())
            here = git("-C", folder, "describe", "--tags", "--match", "v[0-9]*") or git("-C", folder, "rev-parse", "--short", "HEAD") or "?"
            out.append("local clone %s%s" % (tag or "without a tag", ", now at " + readable(here) if here != tag else ""))
        if not self.offline:
            listed = git("ls-remote", "--tags", "--refs", part["repository"])
            if listed is None:
                out.append("on the network: cannot see it; it is private, or there is no network")
            else:
                out.append("on the network " + (newest(line.split("refs/tags/")[-1] for line in listed.splitlines()) or "no version tag"))
        return "; ".join(out) or "cannot see it"

    def commit(self, part, version):
        """The whole number of the commit, or None"""
        short = re.search(r"\+\d+\.g([0-9a-f]+)$", version)
        folder = self.clone(part)
        if folder:
            found = git("-C", folder, "rev-parse", "--verify", "-q", (short.group(1) if short else version) + "^{commit}")
            if found:
                return found
        if not self.offline and not short:
            lines = (git("ls-remote", "--tags", part["repository"], version, version + "^{}") or "").splitlines()
            if lines:
                return lines[-1].split()[0]
        return None


def readable(text):
    """v0.1.0-3-g1a2b3c4 -> v0.1.0+3.g1a2b3c4, as in names of images"""
    return re.sub(r"-(\d+)-(g[0-9a-f]+)$", r"+\1.\2", text)


def fetch(url, expected=None):
    print("get   " + url, flush=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "image-builder"}), timeout=60) as r:
            data = r.read()
    except (urllib.error.URLError, OSError) as e:
        fail("%s: %s" % (url, e))
    if expected and hashlib.sha256(data).hexdigest() != expected:
        fail("%s has the wrong checksum: expected %s, found %s" % (url, expected, hashlib.sha256(data).hexdigest()))
    return data


def content(part, data):
    """What the download gives: path below INPUTS -> content"""
    if "unpack" not in part:
        return {part["file"]: data}
    out, top = {}, part["unpack"].strip("/") + "/"
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for m in tar:
            name = os.path.normpath(m.name)
            if m.isreg() and name.startswith(top):
                out[part["file"] + name[len(top):]] = tar.extractfile(m).read()
    return out


def checksum(part, files):
    name = part["file"]
    return parts.digest({n[len(name):]: d for n, d in files.items()}) if name.endswith("/") else hashlib.sha256(files[name]).hexdigest()


def in_folder(part, folder):
    """Path below INPUTS -> content, of one part"""
    name = part["file"]
    if name.startswith("firmware/"):
        folder = define.TOP
    if name.endswith("/"):
        return {name + n: d for n, d in build.files_below(os.path.join(folder, name)).items()}
    at = os.path.join(folder, os.path.dirname(name))
    found = [os.path.join(os.path.dirname(name), n) for n in (os.listdir(at) if os.path.isdir(at) else []) if fnmatch.fnmatchcase(n, os.path.basename(name))]
    if len(found) > 1:
        fail("more than one %s in %s" % (name, folder))
    return {name: build.read(os.path.join(folder, n)) for n in found}


def show(listed, repositories):
    for name, part in listed.items():
        print("%s\n    file    %s\n    listed  %s\n    newest  %s" % (name, part["file"], part["version"], repositories.state(part)))
        if "note" in part:
            print("    note    " + part["note"])


def fetch_all(listed, folder):
    missing = []
    for name, part in listed.items():
        have = in_folder(part, folder)
        if have and checksum(part, have) == part["sha256"]:
            print("ok    %s is there" % part["file"])
            continue
        if "download" not in part:
            missing.append("%s: %s, version %s%s" % (part["file"], part["repository"], part["version"], " (%s)" % part["note"] if "note" in part else ""))
            continue
        if have:
            fail("%s in %s is another version; take it away first" % (part["file"], folder))
        files = content(part, fetch(part["download"], part.get("download-sha256", part["sha256"])))
        if checksum(part, files) != part["sha256"]:
            fail("%s: the archive has other files than the list says" % name)
        for path, data in files.items():
            path = os.path.join(folder, path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        print("ok    %s, version %s" % (part["file"], part["version"]))
    if missing:
        print("not to be fetched here, put them there yourself:\n  " + "\n  ".join(missing))


def inside(files):
    """The version that a program or the archive of the system has in it, or None"""
    if len(files) == 1 and next(iter(files)).endswith(".tar.gz"):
        with tarfile.open(fileobj=io.BytesIO(*files.values())) as tar:
            for m in tar:
                if m.name == "./usr/share/gluur/alpine-version":
                    return tar.extractfile(m).read().decode().strip()
        return None
    found = {m.group(1).decode() for d in files.values() for m in re.finditer(rb"(?<![\d.])(\d+\.\d+\.\d+-dev\.\d+(?:\+\d+\.g[0-9a-f]{7,12})?)", d)}
    found.discard("1.2.3-dev.4")  # the example in the texts of the server
    return "v" + found.pop() if len(files) == 1 and len(found) == 1 else None


def update(path, listed, folder, versions, repositories):
    for name in versions:
        if name not in listed:
            fail("no part %s; there are: %s" % (name, ", ".join(listed)))
    for name, part in listed.items():
        have = in_folder(part, folder)
        if not have:
            print("same  %s: no %s in the folder" % (name, part["file"]))
            continue
        value, version = checksum(part, have), versions.get(name)
        if value == part["sha256"] and version in (None, part["version"]):
            print("same  %s: %s" % (name, part["version"]))
            continue
        marked = inside(have)
        if version and marked and version != marked:
            fail("%s: the file says that it is %s, not %s" % (name, marked, version))
        version = version or marked
        if not version:
            fail("%s: the file is another one, and does not say its version. Add \"%s=VERSION\"" % (name, name))
        new = dict(part, version=version, sha256=value)
        commit = repositories.commit(part, version)
        if not commit and part["repository"].startswith("https://github.com/gluur/"):
            fail("%s: no version %s in %s, or it cannot be seen" % (name, version, part["repository"]))
        new["commit"] = commit or ""
        if "download" in part:
            new["download"] = part["download"].replace(part["version"], version)
            data = fetch(new["download"])
            if checksum(part, content(part, data)) != value:
                fail("%s: the file in the folder is not the one of version %s" % (name, version))
            if "unpack" in part:
                new["download-sha256"] = hashlib.sha256(data).hexdigest()
        listed[name] = new
        print("new   %s: %s -> %s" % (name, part["version"], version))
    parts.save(path, listed)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("show", "fetch", "update"))
    p.add_argument("device")
    p.add_argument("inputs", nargs="?")
    p.add_argument("versions", nargs="*", metavar="PART=VERSION")
    p.add_argument("--local", default=os.path.dirname(define.TOP), metavar="FOLDER")
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()
    if (a.what == "show") == bool(a.inputs) or a.versions and a.what != "update" or any("=" not in v for v in a.versions):
        p.error("see --help")
    try:
        path = os.path.join(define.load(a.device).HERE, parts.NAME)
        listed = parts.load(path)
        if not listed:
            fail("no images/%s/%s" % (a.device, parts.NAME))
        repositories = Repositories(a.local, a.offline)
        if a.what == "show":
            show(listed, repositories)
        elif a.what == "fetch":
            fetch_all(listed, a.inputs)
        else:
            update(path, listed, a.inputs, dict(v.split("=", 1) for v in a.versions), repositories)
    except (define.Wrong, parts.Wrong) as e:
        fail(str(e))


if __name__ == "__main__":
    main()
