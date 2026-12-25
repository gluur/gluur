# SPDX-License-Identifier: GPL-3.0-only
"""Makes an ext4 file system from a list of files, with mke2fs and debugfs.

The files never exist as such on the machine that builds. So owners and modes do
not depend on who builds, and names that differ only in case (kernel modules
have some) are no problem on a Mac.
"""
import os
import shutil
import stat
import subprocess
import tempfile

# Our own list, so that the machine's settings have no say. Without orphan_file,
# which is newer than the kernel (5.10).
CONFIG = """[defaults]
	base_features = sparse_super,large_file,filetype,resize_inode,dir_index,ext_attr
[fs_types]
	ext4 = {
		features = has_journal,extent,huge_file,flex_bg,metadata_csum,64bit,dir_nlink,extra_isize
	}
	small = {
		inode_ratio = 8192
	}
"""
PLACES = "/usr/sbin", "/sbin", "/opt/homebrew/opt/e2fsprogs/sbin", "/usr/local/opt/e2fsprogs/sbin"


def tool(name):
    path = shutil.which(name, path=os.pathsep.join((os.environ.get("PATH", ""),) + PLACES))
    if not path:
        raise SystemExit("%s not found: e2fsprogs is needed" % name)
    return path


def _quote(path):
    if any(c in path for c in '"\n\r'):
        raise SystemExit("cannot write this name: %r" % path)
    return '"%s"' % path


def make(target, size, label, uuid, time, entries):
    """entries: path -> (mode with type, content or link target), sorted here."""
    env = dict(os.environ, SOURCE_DATE_EPOCH=str(time), E2FSPROGS_FAKE_TIME=str(time),
               MKE2FS_CONFIG=target + ".conf", LC_ALL="C")
    with open(target + ".conf", "w") as f:
        f.write(CONFIG)
    with open(target, "wb") as f:
        f.truncate(size)
    subprocess.run([tool("mke2fs"), "-q", "-F", "-t", "ext4", "-b", "4096", "-i", "8192", "-I", "256", "-m", "1",
                    "-J", "size=16", "-L", label, "-U", uuid,
                    "-E", "hash_seed=%s,root_owner=0:0,lazy_itable_init=0,lazy_journal_init=0" % uuid, target],
                   check=True, env=env)
    os.remove(target + ".conf")
    with tempfile.TemporaryDirectory(prefix="ext4.") as work:
        commands = ["set_current_time @%d" % time]
        for number, path in enumerate(sorted(entries)):
            mode, content = entries[path]
            parent, _, name = path.rpartition("/")
            commands.append("cd %s" % _quote(parent or "/"))
            if stat.S_ISDIR(mode):
                commands.append("mkdir %s" % _quote(name))
            elif stat.S_ISLNK(mode):
                commands.append("symlink %s %s" % (_quote(name), _quote(content.decode())))
            else:
                source = os.path.join(work, str(number))
                with open(source, "wb") as f:
                    f.write(content)
                commands.append("write %s %s" % (_quote(source), _quote(name)))
            values = {"mode": "0%o" % mode, "uid": 0, "gid": 0}
            values.update((t, "@%d" % time) for t in ("atime", "mtime", "ctime", "crtime"))
            commands += ["set_inode_field %s %s %s" % (_quote(name), k, v) for k, v in values.items()]
        script = os.path.join(work, "script")
        with open(script, "w") as f:
            f.write("\n".join(commands) + "\n")
        done = subprocess.run([tool("debugfs"), "-w", "-f", script, target], env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # debugfs goes on after an error and returns 0. It echoes each command.
    said = [line for line in (done.stdout + done.stderr).splitlines()
            if line and not line.startswith(("debugfs:", "debugfs 1.", "Allocated inode:", "Setting current time"))]
    if done.returncode or said:
        raise SystemExit("debugfs: " + "\n".join(said[:20]))
    check = subprocess.run([tool("e2fsck"), "-f", "-n", target], env=env, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if check.returncode:
        raise SystemExit("e2fsck: " + check.stdout)
