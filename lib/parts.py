# SPDX-License-Identifier: BSD-3-Clause
"""The list of parts: which file of which version an image is made from. images/DEVICE/parts.lock has one section for each part:

    [server]
    version = v0.1.0          the tag, or the version of Linux for a kernel; between two tags v0.1.0+3.g1a2b3c4, as in names of images
    commit = 1a2b...          the whole number of the commit
    repository = https://...
    file = server/gluur       name in INPUTS; modules/ is a folder; firmware/... is a file of this repository
    sha256 = ...              for a folder: of the list that `sha256sum` prints for its files, sorted by name
    download = https://...    only if everybody can get it
    download-sha256 = ...     only if the download is an archive ...
    unpack = lib/modules      ... with this folder in it
    note = ...                where else it comes from

tools/parts.py shows, changes and fetches them.
"""
import configparser
import fnmatch
import hashlib
import os
import re

NAME = "parts.lock"
KEYS = ("version", "commit", "repository", "file", "sha256", "download", "download-sha256", "unpack", "note")
NEEDED = ("version", "repository", "file", "sha256")


class Wrong(Exception):
    pass


def digest(files):
    """One checksum over a folder: path -> content"""
    return digest_of_sums({name: hashlib.sha256(data).hexdigest() for name, data in files.items()})


def digest_of_sums(sums):
    text = "".join("%s  %s\n" % (sums[name], name) for name in sorted(sums))
    return hashlib.sha256(text.encode()).hexdigest()


def load(path):
    """Name -> part. Empty if there is no list."""
    if not os.path.exists(path):
        return {}
    c = configparser.ConfigParser(interpolation=None, default_section=" ")
    try:
        with open(path, encoding="utf-8") as f:
            c.read_file(f)
    except configparser.Error as e:
        raise Wrong("%s: %s" % (NAME, e))
    parts = {name: dict(c[name]) for name in c.sections()}
    for name, part in parts.items():
        for key in NEEDED:
            if not part.get(key):
                raise Wrong("%s: [%s] has no %s" % (NAME, name, key))
        for key in part:
            if key not in KEYS:
                raise Wrong("%s: [%s] has an unknown word: %s" % (NAME, name, key))
        for key in "sha256", "download-sha256":
            if key in part and not re.fullmatch("[0-9a-f]{64}", part[key]):
                raise Wrong("%s: [%s] %s is not a checksum" % (NAME, name, key))
        if ("unpack" in part) != ("download-sha256" in part) or "unpack" in part and "download" not in part:
            raise Wrong("%s: [%s] an archive needs download, download-sha256 and unpack" % (NAME, name))
        if "download" in part and not part["download"].startswith("https://"):
            raise Wrong("%s: [%s] download must start with https://" % (NAME, name))
    if len({p["file"] for p in parts.values()}) != len(parts):
        raise Wrong(NAME + ": two parts with one file")
    return parts


def save(path, parts):
    """Writes the values. The comment at the top stays."""
    head = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.startswith(("#", "\n")):
                break
            head.append(line)
    text = "".join(head).rstrip("\n") + "\n"
    for name, part in parts.items():
        text += "\n[%s]\n" % name + "".join("%s = %s\n" % (key, part[key]) for key in KEYS if part.get(key))
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)


def found(part, sums):
    """The checksum of this part, from the sums of a build (name -> checksum), or None"""
    name = part["file"]
    if name.endswith("/"):
        inside = {n[len(name):]: v for n, v in sums.items() if n.startswith(name)}
        return digest_of_sums(inside) if inside else None
    names = [n for n in sums if fnmatch.fnmatchcase(n, name)]
    return sums[names[0]] if len(names) == 1 else None


def differences(parts, sums, ignore):
    """Part or input -> what is wrong. `ignore` are the names in `sums` that need no entry."""
    wrong = {}
    for name, part in parts.items():
        have = found(part, sums)
        if have != part["sha256"]:
            wrong[name] = "%s is not version %s: expected %s, found %s" % (part["file"], part["version"], part["sha256"], have or "no such file")
    for n in sorted(set(sums) - set(ignore)):
        if not any(n.startswith(p["file"]) if p["file"].endswith("/") else fnmatch.fnmatchcase(n, p["file"]) for p in parts.values()):
            wrong[n] = "%s is not in the list" % n
    return wrong


def describe(parts, wrong):
    """Lines for the manifest"""
    lines = []
    for name, part in parts.items():
        text = "NOT AS LISTED" if name in wrong else " ".join([part["version"]] + ([part["commit"]] if "commit" in part else []))
        lines.append("  %s: %s  %s" % (name, text, part["repository"]))
    return lines
