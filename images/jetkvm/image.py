# SPDX-License-Identifier: BSD-3-Clause
"""Complete system for the JetKVM: the image `luckfox-picokvm`, which is for both boards, with another name. See README.md."""
import define

BASE = define.load("luckfox-picokvm")
IMAGE = BASE.IMAGE
prepare, assemble = BASE.prepare, BASE.assemble
