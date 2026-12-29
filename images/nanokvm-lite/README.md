# Image for the NanoKVM Lite

The complete system of the [image for the Cube and PCIe](../nanokvm/README.md), without power control and display. The Lite has the base
hardware of the Cube but not these two parts, and no program can tell the boards apart. So the image says it, in the file `/etc/gluur-board`.

> [!WARNING]
> This is a test version. The boot loader and the system were tested on a NanoKVM Cube and a NanoKVM PCIe. Keep the card that works now as the way back.

    ./build-image.sh INPUTS nanokvm-lite

This writes `out/gluur-nanokvm-lite-VERSION.img`. The inputs, [`parts.lock`](../nanokvm/parts.lock), the partitions and the use are the
same as for the other image; its page describes them.

## Features

- No power and reset buttons: not in the web page, not for programs, and the pins stay alone
- Not: The display shows the name that is announced now, such as `gluur-2.local`
- Not: The small display, with address and state
- Not: The small display works from the boot loader on, also at the first start; the device finds out by itself which one it has

All others are [those of the other image](../nanokvm/README.md#features).

## Serial port

As on [the other image](../nanokvm/README.md#serial-port), at these pins of the header:

| Adapter, 3.3 V | NanoKVM Lite |
|---|---|
| RXD | `A19`, which is UART1 TX |
| TXD | `A18`, which is UART1 RX |
| GND | `GND`, beside them |

## The wrong card

| Card for | in | Result |
|---|---|---|
| Lite | Cube or PCIe | works, without buttons and display |
| Cube and PCIe | Lite | works, with buttons on the page that do nothing |

## Updates of the system

The signed file names the boards for which it is. This one is for `nanokvm-lite` only:

    gluur-sign prepare --system VERSION SERVER nanokvm-lite update.tosign out/gluur-nanokvm-lite-VERSION.kernel out/gluur-nanokvm-lite-VERSION.system

The device takes no system for another board. An update of only the server is the same for all.

## Tests

The tests of the other image take this one too: [`features.py`](../nanokvm/tests/features.py) knows from the image what to look for.
`tests/same.py` compares both images, made from the same inputs:

    images/nanokvm-lite/tests/same.py out/gluur-nanokvm-VERSION.img out/gluur-nanokvm-lite-VERSION.img

`tests/start.py` starts both in QEMU, looks for power control and display in the page and the system, and checks that each takes only its
own updates of the system:

    images/nanokvm-lite/tests/start.py UBOOT KERNEL LITE CUBE PROGRAMS WORK
