# Test card for the Luckfox PicoKVM

A card for the first start of our own kernel and server on this board (RV1106, 32-bit ARM). It is not a system for daily use.

> [!WARNING]
> **This has never started on a real board.** It is only for people who have a serial cable and can put the original software back.

    ./build-image.sh INPUTS picokvm

This writes `out/gluur-picokvm-VERSION.img`, with `.sha256` and `.manifest.txt`. It needs only Python 3.9.

## Inputs

| File | Contents |
|---|---|
| `spl.bin` | First stage of U-Boot (`spl/u-boot-spl.bin`), at most 160 KiB |
| `u-boot.itb` | U-Boot with its device tree. It has to start `zimage`, `board.dtb` and `initrd.gz` from the first partition |
| `zimage`, `board.dtb` | Kernel and device tree of the PicoKVM |
| `modules/RELEASE/` | Modules of that kernel |
| `busybox` | BusyBox for ARM, linked statically |
| `server/gluur` | The Gluur server for ARM, linked statically |
| `usb-id`, `private-image` | As for the other boards, see the main [README](../README.md#inputs) |

The boot loader and kernel will get their own repositories, `boot-rv1106` and `linux-rv1106`, when they have started on a board. The server is not public
yet. The memory file of Rockchip is in [`firmware/rv1106`](../firmware/README.md).

## Layout

| Place | Contents |
|---|---|
| 32 KiB | Header for the chip, Rockchip's memory file, first stage |
| 8 MiB | U-Boot |
| 16 MiB | FAT16 partition `GLUUR` with everything else |

The board also has storage of its own (eMMC). Which of the two the chip starts from first is not documented. In Luckfox's source, the first stage looks for U-Boot
on the card first. So this card may start in both cases, but that is **not tested**.

## What it does

- The whole system runs in memory. Users and settings are gone after a restart.
- It writes `report-1.txt` to `report-4.txt` to its partition: after the start, after the network and a test of the HDMI input, 30 seconds after the server
  starts, and 5 minutes later. They contain the network address of the device.
- The page is at `https://` with the address of the device. The first visitor makes the administrator.
- There is no login over the network. The serial line (UART2, 115200) has a shell.

## Tests

    tests/picokvm.sh INPUTS                 # a good image, and wrong inputs
    tests/picokvm.sh --start IMAGE QEMU     # kernel, system and server in a virtual machine

The second one proves nothing about the memory file, the first stage, U-Boot or the hardware of the board.
