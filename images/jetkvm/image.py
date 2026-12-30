# SPDX-License-Identifier: BSD-3-Clause
"""Complete system for the JetKVM: the image `picokvm` for the other board. See README.md."""
import dataclasses

import define

BASE = define.load("picokvm")
IMAGE = dataclasses.replace(BASE.IMAGE, boards=("JetKVM",), warning="this image has never started on a real board")
prepare, assemble = BASE.prepare, BASE.assemble
