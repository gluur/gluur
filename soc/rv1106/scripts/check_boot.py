#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Checks the boot loader of the RV1106: check_boot.py SPL.BIN U-BOOT.ITB"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib"))
import fit  # noqa: E402

with open(sys.argv[1], "rb") as f:
    spl = f.read()
with open(sys.argv[2], "rb") as f:
    blob = f.read()
if not 0 < len(spl) <= 160 << 10:
    sys.exit("the first stage has %d bytes" % len(spl))

# The programs stand behind the tree, from the next 512 bytes on.
tree = fit.nodes(blob)
base = struct.unpack(">I", blob[4:8])[0] + 511 & ~511
for path, node in tree.items():
    if "data-offset" in node:
        at, size = (struct.unpack(">I", node[k])[0] for k in ("data-offset", "data-size"))
        node["data"] = blob[base + at:base + at + size]
        if len(node["data"]) != size:
            sys.exit("cut off: " + path)
hashes = [p for p in tree if "/hash" in p]
fit.verify(tree)
uboot = tree["/images/uboot"]
if len(hashes) != 2 or struct.unpack(">I", uboot["load"])[0] != 0x200000:
    sys.exit("not the form of u-boot.its")

# The first stage takes U-Boot first from the storage that the chip started from.
if spl.count(b"same-as-spl\0/mmc@ffaa0000\0") != 1 or spl.count(b"\0/mmc@ffa90000\0") < 1:
    sys.exit("the first stage does not look first where the chip started")
# The start command reads only that storage, and writes nothing. Linux gets the storage of the board (mmc 0) only if it started from there.
command = re.findall(rb"\0bootcmd=([^\0]*)", uboot["data"])
if len(command) != 1 or b"bootz" not in command[0]:
    sys.exit("start command: %r" % command)
if re.search(rb"write|erase|saveenv|fuse|otp", command[0]):
    sys.exit("the start command writes: %r" % command[0])
if set(re.findall(rb"load mmc (\S+)", command[0])) != {b"${devnum}:1"} or b"if test ${devnum} = 0; then fdt addr" not in command[0]:
    sys.exit("the start command uses other storage than the one it started from: %r" % command[0])
# Each display: its boards are in our device trees for Linux, and its pins, clock and light are those of Linux.
DTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kernel", "dts")
texts = {}
for name in os.listdir(DTS):
    with open(os.path.join(DTS, name)) as f:
        texts[name] = f.read()
nodes = fit.nodes(tree["/images/fdt"]["data"])
places = {struct.unpack(">I", n["phandle"])[0]: path for path, n in nodes.items() if "phandle" in n}


def cells(node, name):
    return struct.unpack(">%dI" % (len(node[name]) // 4), node[name])


def part(text, name):
    begin = text.index("\n&%s {" % name)
    return text[begin:text.index("\n};", begin)]


def number(pattern, text):
    found = re.findall(pattern, text)
    if len(found) != 1:
        sys.exit("%d times in the device tree for Linux: %s" % (len(found), pattern))
    return found[0]


screens = {path: n for path, n in nodes.items() if path.startswith("/gluur-screen-") and path.count("/") == 1}
for path, file in (("/gluur-screen-picokvm", "rv1106g3-luckfox-picokvm.dts"), ("/gluur-screen-jetkvm", "rv1106g3-jetkvm-v2.dtsi")):
    if path not in screens:
        sys.exit("no " + path)
    node, linux = screens.pop(path), texts[file]
    for board in node["boards"].decode().rstrip("\0").split("\0"):
        if not any('compatible = "%s",' % board in text for text in texts.values()):
            sys.exit("%s: Linux has no board %s" % (path, board))
    for line in "dc", "reset":
        # The driver of Linux takes "active" of the reset line for a panel that works, U-Boot for one that is reset.
        bank, pin, low = cells(node, line + "-gpios")
        if low != (line == "reset"):
            sys.exit("%s: %s the wrong way round" % (path, line))
        linux_bank, port, linux_pin = number(line + r"-gpios = <&gpio(\d) RK_P([A-D])(\d) GPIO_ACTIVE_HIGH>", part(linux, "panel"))
        if not places[bank].endswith("/gpio@ff5%d0000" % (int(linux_bank) + 2)) or pin != "ABCD".index(port) * 8 + int(linux_pin):
            sys.exit("%s: another pin than in Linux for %s" % (path, line))
        # The same pin has to be a GPIO.
        pins = [cells(nodes[places[p]], "rockchip,pins") for p in cells(node, "pinctrl-0")]
        if not any((int(linux_bank), pin, 0) == group[i:i + 3] for group in pins for i in range(0, len(group), 4)):
            sys.exit("%s: the pin for %s is no GPIO" % (path, line))
    light, channel, period, _ = cells(node, "pwms")
    linux_light, linux_period = number(r"pwms = <&pwm(\d+) 0 (\d+) 0>", part(linux, "backlight"))
    pwm = nodes[places[light]]
    pwm_pins = number(r"&pwm%s {\s*(?:pinctrl-names = \"default\";\s*)?pinctrl-0 = <&(\w+)>" % linux_light, linux)
    if channel or period != int(linux_period) or not places[cells(pwm, "pinctrl-0")[0]].endswith("/" + pwm_pins.replace("_", "-")) or pwm["status"] != b"okay\0":
        sys.exit("%s: another light than in Linux" % path)
    speed = number(r"spi-max-frequency = <(\d+)>", part(linux, "panel"))
    size = [number(r"%s = <(\d+)>" % n, linux) for n in ("hactive", "vactive")]
    if (cells(node, "spi-max-frequency")[0], cells(node, "width")[0], cells(node, "height")[0]) != tuple(map(int, (speed, *size))):
        sys.exit("%s: another rate or size than in Linux" % path)
    if not places[cells(node, "clocks")[0]].startswith("/clock-controller") or node["compatible"] != b"gluur,boot-screen\0":
        sys.exit("%s: no clock" % path)
if screens:
    sys.exit("not checked: %s" % sorted(screens))
if b"GLUURPIC" not in uboot["data"]:
    sys.exit("no pictures in U-Boot")
print("first stage %d bytes, U-Boot %d bytes" % (len(spl), len(uboot["data"])))
