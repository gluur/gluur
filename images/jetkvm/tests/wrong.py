# SPDX-License-Identifier: BSD-3-Clause
"""The same wrong inputs as for the image from which this one is made"""
import os

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "picokvm", "tests", "wrong.py")) as f:
    exec(f.read())
