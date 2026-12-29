# Image for the NanoKVM PCIe

The complete system of the [image `nanokvm`](../nanokvm/README.md). The only difference is one line in `uEnv.txt` on the first partition:

    gluur_screen=pcie

With it the boot loader shows its state on the small display from the first start on. The boot loader cannot find out which display is there,
and a search would touch lines that have other uses on other boards. So each device has its own image.

> [!WARNING]
> This is a test version. The screens of the boot loader were not tried on a device yet. Keep the card that works now as the way back.

    ./build-image.sh INPUTS nanokvm-pcie

This writes `out/gluur-nanokvm-pcie-VERSION.img`. The inputs, [`parts.lock`](../nanokvm/parts.lock), the partitions, the use and all other
features are the same as for the image `nanokvm`; its page describes them.

## Features

- The small display works from the boot loader on, also at the first start

All others are [those of the image `nanokvm`](../nanokvm/README.md#features).

## The wrong card

| Card for | in | Result |
|---|---|---|
| PCIe | Cube | works; the display stays dark until Linux runs |
| PCIe | Lite | works, with buttons on the page that do nothing |
| PCIe | a first series ("alpha") of the NanoKVM | **do not use it**: there the data line of the display is the reset line of the attached computer. Take the image `nanokvm` |

## Updates of the system

The Cube and the PCIe share one update, [that of the image `nanokvm`](../nanokvm/README.md#updates-of-the-system). It never changes the first
partition, so the name of the display stays.
