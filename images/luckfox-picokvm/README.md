# Image for the JetKVM and the Luckfox PicoKVM

A complete system for both boards, which have the chip RV1106 of Rockchip: boot loader, kernel, Alpine Linux and the Gluur server. The boot
loader looks for the touch panel of a JetKVM. If it does not answer, the board is a PicoKVM.

> [!WARNING]
> **This is in development.** It starts from the card of a JetKVM, and from a card and the eMMC of a PicoKVM. Nobody tried it on
> the original JetKVM, which has eMMC and no card slot. It is for people who can put the original software back. Begin with the [test card](../picokvm-test/README.md).

    images/luckfox-picokvm/inputs.sh ALPINE GLUUR
    ./build-image.sh out/rv1106/inputs luckfox-picokvm

This writes `out/gluur-luckfox-picokvm-VERSION.img`, with `.sha256` and `.manifest.txt`, and the two parts of an update. The definition is in
[`image.py`](image.py). With `jetkvm` in place of `luckfox-picokvm` you get the same files with the name of the [JetKVM](../jetkvm/README.md).

## Features

- The web page, over HTTPS with a certificate that the device makes itself
- The first visitor chooses name and password of the administrator; nobody after that can
- The name `gluur.local` in the local network
- The device can be made as new, with one empty file on a card with the name `GLUUR`
- SSH is off in a new device
- SSH for root, once you switch it on in the web page: with the password of the first administrator, or with a key
- The system is in the storage of the device (eMMC), or on a memory card
- A memory card is optional. With one, the images for the virtual drive are on it
- A card with other files is not used and not changed, until an administrator agrees in the web page to erase it
- Settings from a card with the name `GLUUR`, which nobody has to use
- Each part of the server has a locked account of its own
- Drivers for the HDMI input and the video encoder, all open
- The touch screen, with address and state
- Our server only
- Room for two complete systems, so that an update can go back; the first one is in the image
- The system is read-only; settings, keys and logs have a partition of their own
- A new system whose server does not start is given up, and a system that hangs restarts
- The clock is set over the network, from time servers of your choice
- The part of the server that looks for updates reaches only DNS and HTTPS
- The manifest names the version of each part

This is the list in [`features`](features).

## Inputs

[`inputs.sh`](inputs.sh) collects them after `soc/build.sh rv1106 all boot`.

| Input | Contents |
|---|---|
| `spl.bin` | First stage of U-Boot, from [`soc/rv1106/boot`](../../soc/rv1106/boot/README.md) |
| `u-boot.itb` | U-Boot, from the same build |
| `boot.fit` | Kernel and the device trees of both boards, from [`soc/rv1106`](../../soc/rv1106/README.md) |
| `gluur,st7789v.bin` | Commands that start the display, from the same build |
| `modules/RELEASE/` | Modules of that kernel |
| `gluur-alpine-*-armv7.tar.gz` | The system, from [`gluur/alpine`](https://github.com/gluur/alpine) with `ARCH=armv7` |
| `server/gluur` | The server for ARM, from [`gluur/server`](https://github.com/gluur/server) |
| `licences/` | The licences of the parts of the server, from `tools/licences.py` there, and those of the kernel and the boot loader, which `inputs.sh` puts together. Without them the builder says that it is no release |
| `usb-id` | Optional: vendor and product number of the USB device, such as `1234:abcd`. With `none` there is no USB device. Without the file it is the number of the server, `1d6b:0104` |
| `authorized_keys` | Optional: public SSH keys that may log in as root |
| `private-image` | Optional, any text: this image is never released. Only then may `usb-id` be a number for tests |

The memory file of Rockchip is the only closed part. It is in [`firmware/rv1106`](../../firmware/README.md).

## Storage

The JetKVM with a card slot has no other storage: its system is on the card, with everything else. The rest of this part is about devices with
eMMC.

They need no memory card. The system, the users and the settings are in the eMMC, and the images for the virtual drive too.

| Card in the device at the start | Images for the virtual drive |
|---|---|
| none | in the eMMC |
| made ready by Gluur | on the card. Those in the eMMC stay there, and the page says how many there are |
| anything else | in the eMMC. The card is not mounted and not changed. An administrator can erase it in the page, for our use |

If the card is taken out while it is in use, the virtual drive ends and everything else goes on.

The same image also starts from a card, for a first try without a change of the eMMC. Then the eMMC, which has the original system, is
switched off in the device tree, so nothing can change it.

The chip looks at the eMMC first:

| On the eMMC | With a Gluur card in the device |
|---|---|
| The original system | Its first stage finds our U-Boot on the card, and Gluur starts from the card |
| Gluur | Gluur starts from the eMMC, also if the card has a system |

## Layout

From 32 MB on it is that of [the NanoKVM](../nanokvm/README.md#layout), in the eMMC or on a card.

| From | Contents |
|---|---|
| 32 KiB | First stage: memory file and SPL |
| 8 MiB | U-Boot |
| 16 MiB | Partition 1, FAT16, `boot`: `uenv.txt` with the commands for U-Boot. An update never writes it |
| 32 MiB | Partition 3, FAT16, `GLUUR`: settings, optional |
| 48 MiB | The mark that says which system starts |
| 49 MiB | Partition 2: system a |
| 305 MiB | Partition 4, around those from 5 on: kernel a (5), kernel b (6), system b (7), settings and logs (8), `/data` (9) |

Each kernel partition has one U-Boot image with the kernel and four device trees: both boards, each for a start from the eMMC and from
a card. U-Boot refuses it if one bit is wrong, and then starts the other system.

## Settings on a card (optional, for advanced users)

[`gluur.toml.example`](../nanokvm/card/gluur.toml.example) explains the file. With the system in the eMMC, the volume `GLUUR` is inside the device, where a
computer cannot reach it. So the device also takes `gluur.toml` from a memory card with FAT that has the name `GLUUR`.

An empty file `factory-reset` on that card erases all settings, see the [page of the NanoKVM](../nanokvm/README.md#factory-reset).

## Tests

    images/luckfox-picokvm/tests/uboot.sh SOURCE OUT          # makes the U-Boot of the board for a machine of QEMU
    images/luckfox-picokvm/tests/uboot.py UBOOT WORK          # which system starts, for each state of the mark, and with damaged kernels
    images/luckfox-picokvm/tests/start.py IMAGE WORK          # complete starts: an eMMC with and without a card, settings, and from a card
    images/luckfox-picokvm/tests/update.py ...                # an update of the whole system over the web page; its head says what it needs
    tests/inputs.py INPUTS luckfox-picokvm                 # the same image twice, and wrong inputs

`start.py` and `update.py` need an image with the kernel for tests: `VARIANT=vm soc/build.sh rv1106 all`. No test here shows that the memory setup, the
first stage, the eMMC, video, USB or the display work.
