# SPDX-License-Identifier: BSD-3-Clause
"""The files of a system: path -> (mode with type, content or link target). They never exist as such on the machine that builds."""
import io
import os
import stat
import tarfile
import zlib

from checks import fail


class System(dict):
    time = 0  # of the newest file

    def folder(self, path, mode=0o755):
        parent = os.path.dirname(path)
        if parent != "/" and parent not in self:
            self.folder(parent)
        self[path] = stat.S_IFDIR | mode, b""

    def add(self, path, content, mode=0o644):
        parent = os.path.dirname(path)
        if parent != "/" and parent not in self:
            self.folder(parent)
        self[path] = stat.S_IFREG | mode, content

    def link(self, path, target):
        self[path] = stat.S_IFLNK | 0o777, target.encode()

    def is_folder(self, path):
        return path in self and stat.S_ISDIR(self[path][0])

    def text(self, path):
        return self[path][1].decode()

    def unpack(self, name, data):
        """Adds the files of a .tar.gz."""
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
                for m in tar:
                    self._member(tar, m)
        except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
            fail("%s is damaged: %s" % (name, e))

    def _member(self, tar, m):
        path = os.path.normpath("/" + m.name)
        self.time = max(self.time, int(m.mtime))
        if path == "/":
            return
        if m.uid or m.gid:
            fail("not owned by root in the archive: " + path)
        if m.isdir():
            self[path] = stat.S_IFDIR | m.mode, b""
        elif m.issym():
            self.link(path, m.linkname)
        elif m.islnk():
            self[path] = self[os.path.normpath("/" + m.linkname)]
        elif m.isreg():
            self[path] = stat.S_IFREG | m.mode, tar.extractfile(m).read()
        else:
            fail("unexpected kind of file in the archive: " + path)
