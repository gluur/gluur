#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Puts another OpenSBI and U-Boot into a fip.bin: fip_replace.py FIPTOOL.PY FIP.BIN OPENSBI.BIN U-BOOT.BIN

FIPTOOL.PY is Sophgo's own program, from the source of the first stage.
"""
import importlib.util
import sys
from types import SimpleNamespace

tool, fip, opensbi, uboot = sys.argv[1:]
spec = importlib.util.spec_from_file_location("fiptool", tool)
fiptool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fiptool)

# The first stage expects a head of 32 bytes: a jump over it, a mark, and the address,
# which is 32 bytes lower so that U-Boot itself is at its own.
with open(uboot, "rb") as f:
    program = b"\x6f\x00\x00\x02BL33" + bytes(8) + (0x80200000 - 32).to_bytes(8, "little") + bytes(8) + f.read()
with open(uboot + ".head", "wb") as f:
    f.write(program)

out = fiptool.FIP()
out.read_fip(fip)
out.add_monitor(SimpleNamespace(MONITOR=opensbi))
out.add_loader_2nd(SimpleNamespace(LOADER_2ND=uboot + ".head", compress="lzma"))
with open(fip, "wb") as f:
    f.write(out.make(SimpleNamespace(MONITOR_RUNADDR=0x80000000, BLCP_2ND_RUNADDR=0)))
