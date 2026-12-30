# SPDX-License-Identifier: BSD-3-Clause
"""The displays in a device tree of the boot loader: their boards are in our device trees for Linux, and their pins, clock and light are
those of Linux."""
import os
import re
import struct
import sys

DTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kernel", "dts")
texts = {}
for name in os.listdir(DTS):
    with open(os.path.join(DTS, name)) as f:
        texts[name] = f.read()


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


def check(nodes):
    places = {struct.unpack(">I", n["phandle"])[0]: path for path, n in nodes.items() if "phandle" in n}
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
            # The device trees for Linux here still have that the other way round, so only the pin is compared with them.
            bank, pin, low = cells(node, line + "-gpios")
            if low != (line == "reset"):
                sys.exit("%s: %s the wrong way round" % (path, line))
            linux_bank, port, linux_pin = number(line + r"-gpios = <&gpio(\d) RK_P([A-D])(\d) GPIO_ACTIVE_(?:HIGH|LOW)>", part(linux, "panel"))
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
