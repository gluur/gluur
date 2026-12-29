#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Starts the kernel, system and server of an image in QEMU.

    images/picokvm-test/tests/start.py IMAGE

QEMU=COMMAND names another program than qemu-system-arm, with its options. This says nothing about the memory file, the first stage, U-Boot
or the hardware: the virtual machine starts the kernel itself and is another board.
"""
import gzip
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib"))
import cpio  # noqa: E402
import define  # noqa: E402
import fat16  # noqa: E402

card, = (p for p in define.load("picokvm-test").IMAGE.disk if isinstance(p, define.Fat))
with open(sys.argv[1], "rb") as f:
    f.seek(card.start)
    partition = f.read(card.size)
files = fat16.read(partition)
init = cpio.read(gzip.decompress(files["initrd.gz"]))["init"]
# At the end, show a report instead of waiting.
last = b"\nsleep 300; save 4\n"
if init.count(last) != 1:
    sys.exit("FAIL: the init changed; correct this test")
init = init.replace(last, b'\nmount -r $card /card; cat /card/report-3.txt; echo "== end"; reboot -f\n')
# The kernel takes several archives one after another. This one brings the card, because the virtual machine has no such reader.
more = gzip.compress(cpio.write({"init": (0o100755, init), "test-disk": (0o100644, partition)}), 1)
with tempfile.TemporaryDirectory() as work:
    for name, data in ("zimage", files["zimage"]), ("initrd", files["initrd.gz"] + more):
        with open(os.path.join(work, name), "wb") as f:
            f.write(data)
    try:
        log = subprocess.run(
            os.environ.get("QEMU", "qemu-system-arm").split() +
            ["-machine", "virt", "-cpu", "cortex-a7", "-m", "512", "-smp", "1", "-nographic", "-no-reboot", "-nic", "none", "-kernel", work + "/zimage",
             "-initrd", work + "/initrd", "-append", "console=ttyAMA0 panic=-1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=float(os.environ.get("LIMIT", "180"))).stdout
    except subprocess.TimeoutExpired as e:
        log = e.stdout or b""
log = log.decode(errors="replace").replace("\r", "")
for words in "== the card is /dev/loop0", "== report 3 written", "web: listening on https", "the first visitor of the page makes the administrator", "\n== end":
    if words not in log:
        sys.exit("FAIL: not seen: %s\n%s" % (words.strip(), log[-3000:]))
    print("ok    " + words.strip())
