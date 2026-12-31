# Test card for the Luckfox PicoKVM

A card for the first start of our own kernel and server on this board (RV1106, 32-bit ARM). It is not a system for daily use.

> [!WARNING]
> **This is only for tests.** It started on a PicoKVM. The light of the display and the picture from HDMI need changes that are not in
> this repository yet. It is only for people who have a serial cable and can put the original software back.

    ./build-image.sh INPUTS picokvm-test

This writes `out/gluur-picokvm-test-VERSION.img`, with `.sha256` and `.manifest.txt`. It needs only Python 3.9. The definition is in
[`image.py`](image.py).

## Inputs

| File | Contents |
|---|---|
| `spl.bin` | First stage of U-Boot (`spl/u-boot-spl.bin`), at most 160 KiB |
| `u-boot.itb` | U-Boot with its device tree. It has to start `zimage`, `board.dtb` and `initrd.gz` from the first partition |
| `zimage`, `board.dtb` | Kernel and device tree of the PicoKVM |
| `gluur,st7789v.bin` | Commands that start the display, made by `soc/rv1106/firmware/make-st7789v.py` |
| `modules/RELEASE/` | Modules of that kernel |
| `busybox` | BusyBox for ARM, linked statically |
| `server/gluur` | The Gluur server for ARM, linked statically |
| `usb-id` | Optional: vendor and product number of the USB device, such as `1234:abcd`. With `none` there is no USB device. Without the file it is the number of the server, `1d6b:0104` |
| `private-image` | Optional, any text: this image is never released. Only then may `usb-id` be a number for tests |

[`inputs.sh`](inputs.sh) collects them from the folder in which `soc/build.sh rv1106 all boot` builds the kernel and the boot loader.

The boot loader is in [`soc/rv1106/boot`](../../soc/rv1106/boot/README.md), the kernel in [`soc/rv1106`](../../soc/rv1106/README.md) and the server in
[`gluur/server`](https://github.com/gluur/server). The memory file of Rockchip is the only closed part. It is in [`firmware/rv1106`](../../firmware/README.md).

## Layout

| Place | Contents |
|---|---|
| 32 KiB | Header for the chip, Rockchip's memory file, first stage |
| 8 MiB | U-Boot |
| 16 MiB | FAT16 partition `GLUUR` with everything else |

The board also has storage of its own (eMMC). The same image is made to start from there too; that was **not tried yet**. It uses only the storage that it
started from: from a card, Linux cannot see the eMMC. The chip looks at the eMMC first. With the original system there, its first stage finds our U-Boot
on the card and starts it.

Writing the image to the eMMC erases the original system. Make a copy of all of it first.

## What it does

- The whole system runs in memory. Users and settings are gone after a restart.
- It writes `report-1.txt` to `report-4.txt` to the partition that it started from: after the start, after the network and a test of the HDMI input, 30 seconds after the server
  starts, and 5 minutes later. They contain the network address of the device.
- The display shows the address and what the server does. In the settings of the page you can also turn on buttons for power and reset there.
- The page is at `https://` with the address of the device. The first visitor makes the administrator.
- There is no login over the network. The serial line (UART2, 115200) has a shell.

## Tests

The general tests are in the page about [building](../../BUILDING.md#tests). Only for this image, from the top folder of the repository:

    images/picokvm-test/tests/start.py IMAGE     # kernel, system and server in a virtual machine

It proves nothing about the memory file, the first stage, U-Boot or the hardware of the board.
