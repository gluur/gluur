# SPDX-License-Identifier: GPL-3.0-only
"""Wrong inputs that only this image can have, for tests/inputs.py, which also gives put, get and remove."""
WRONG = [
    ("not the device tree of the PicoKVM", lambda d: put(d, "board.dtb", get(d, "board.dtb").replace(b"luckfox,picokvm", b"luckfox,another"))),  # noqa: F821
]
