#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Puts the packed kernel behind the loader: pack_kernel.py LOADER IMAGE IMAGE.lz4 OUT"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib"))
import kernel_file  # noqa: E402

data = []
for path in sys.argv[1:4]:
    with open(path, "rb") as f:
        data.append(f.read())
with open(sys.argv[4], "wb") as f:
    f.write(kernel_file.pack(*data))
