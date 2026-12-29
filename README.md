<p align="center"><img src="docs/hero.svg" alt="Gluur: a yellow face peeks over a wall" width="100%"></p>

<p align="center">See and control a computer from your browser, even when its operating system does not run.</p>

<p align="center">
  <a href="https://gluur.github.io">Documentation</a> ·
  <a href="https://gluur.github.io/docs/hardware/">Supported hardware</a> ·
  <a href="https://github.com/gluur/gluur/releases">Downloads</a>
</p>

Gluur is open source software for a KVM over IP: a small device that you connect to the HDMI and USB ports of a computer. You then use that computer from a browser, also in the BIOS, during an installation, or after a crash. Nothing is installed on the computer.

> [!WARNING]
> **Gluur is in development.** For a NanoKVM, there are test versions to [download](https://github.com/gluur/gluur/releases): an image for a new SD card, and an update for a device that already runs Gluur. For the Raspberry Pi and PiKVM, there is a [package](https://github.com/gluur/server/releases). [What works today](https://gluur.github.io/docs/project/status/) has the details.

![The Gluur page in a browser, showing the screen of a simulated computer and buttons for keys, power, disk, full screen, and settings](https://gluur.github.io/img/live.png)

## What Gluur does

- Shows the screen as H.264 video and sends your keyboard and mouse
- Starts the computer from a CD or disk image that you upload
- Presses the power and reset buttons, if you connect them
- Gives each user their own login and permissions, with optional passkeys
- Lets you give each device a name of its own, such as `server-room.local`
- Uses HTTPS only, and needs no cloud service

Not all of this has been tried on every device.

## Devices

| Device | Stage | What was tried on it |
|---|---|---|
| [NanoKVM Cube](https://gluur.github.io/docs/hardware/nanokvm-cube/) | **Supported** | Video, keyboard, mouse, drive, and display work |
| [NanoKVM Lite](https://gluur.github.io/docs/hardware/nanokvm-lite/) | **Supported** | The same base hardware as the Cube, so the same should work. It has no display and no power control |
| [NanoKVM PCIe](https://gluur.github.io/docs/hardware/nanokvm-pcie/) | **Supported** | Video, keyboard, drive, display, and updates work |
| [Raspberry Pi 4](https://gluur.github.io/docs/hardware/raspberry-pi-4/) | In development | Only the video encoder |
| PiKVM [V3](https://gluur.github.io/docs/hardware/pikvm-v3/), [V4 Mini](https://gluur.github.io/docs/hardware/pikvm-v4-mini/), and [V4 Plus](https://gluur.github.io/docs/hardware/pikvm-v4-plus/) | In development | Nothing yet |
| [JetKVM](https://gluur.github.io/docs/hardware/jetkvm/) | In development | Nothing yet |
| Luckfox PicoKVM | In development | Nothing yet. It is our test board for the JetKVM, with a [test card](images/picokvm-test/README.md) |

The Cube and the PCIe card share one SD card image. The Lite gets its own, without power control. For the Raspberry Pi and PiKVM, there is a [package](https://github.com/gluur/server/releases) to try. For the JetKVM and PicoKVM, there is nothing to install yet.

The JetKVM Mini has a microcontroller that cannot run Linux, so Gluur does not work on it.

## Installing on a NanoKVM

You need an SD card of 4 GB or more.

1. Download the image for your device from [Releases](https://github.com/gluur/gluur/releases), and [check it](BUILDING.md#checking-a-release).
2. Write it to the SD card. **This erases the card**, so keep the original one, or a copy of it, to go back.
3. Put the card in the device, and connect HDMI, USB, and the network.
4. Open `https://gluur.local` in a browser. The browser warns about the certificate, because the device made it itself.
5. Choose a name and a password. The first visitor becomes the administrator, so do this right away.

[Setting up a device](https://gluur.github.io/docs/getting-started/setting-up/) explains each step.

Later you can open the card [as a USB drive](images/nanokvm/README.md#the-sd-card-as-a-usb-drive), without taking it out of the device. **Never format it when the computer offers that.**

> [!IMPORTANT]
> Whoever controls the device controls the computer. Do not make the page reachable from the internet. Use a VPN to reach it from outside.

## JetKVM and PicoKVM

Both devices have the same chip, the Rockchip RV1106. The original JetKVM system uses a closed driver for the video encoder. We are building a system for this chip without it.

| Part | State |
|---|---|
| Server for 32-bit ARM, in `gluur/server` | Runs in a virtual machine |
| Power and reset buttons, through the ATX board of JetKVM | Tested against a simulated board |
| Linux 7.3 with an open driver for the H.264 encoder, in [`soc/rv1106`](soc/rv1106/README.md) | Starts in a virtual machine. The encoder has not run on a real chip |
| Boot loader, in [`soc/rv1106/boot`](soc/rv1106/boot/README.md) | Its files have the right form. A test on a device comes next |
| [Test card for the PicoKVM](images/picokvm-test/README.md) | Kernel, system, and server start in a virtual machine |
| [Complete system](images/picokvm/README.md), for the built-in storage or a card | Starts in a virtual machine, with and without a memory card |
| Reading the HDMI input | Tested against a simulated device |
| Touch screen | Works with a simulated display and touch panel |

The open encoder driver comes from a [pull request to the NanoKVM-OS project](https://github.com/dormancygrace/NanoKVM-OS/pull/1552). The first test on a real board will be on a PicoKVM.

## What is open, and what is not

On devices like the NanoKVM, important parts of the video path come only as finished files without source. We replace them with open ones where we can. For the NanoKVM, we wrote the firmware of the H.264 encoder, the control of the video, the encryption driver, and the server. We build its boot loader from open source, in [`soc/sg200x/boot`](soc/sg200x/boot/README.md).

An image also needs some finished files by others. The firmware is in [`firmware/`](firmware/README.md), with its origin and checksums:

| Device | File | Why it is there |
|---|---|---|
| NanoKVM | Firmware for Wi-Fi and Bluetooth | These chips do not work without it |
| NanoKVM | Firmware for the H.265 encoder | For other programs; Gluur itself uses H.264 |
| JetKVM and PicoKVM | Memory setup by Rockchip at the start | The device cannot start without it, and we know of no open version |

The firmware inside the HDMI chip of the NanoKVM is closed too, and stays as it is. [Open video stack](https://gluur.github.io/docs/project/open-video/) lists every part.

## Repositories

| Repository | Contents | Public |
|---|---|---|
| [`gluur/gluur`](https://github.com/gluur/gluur) | This one: images for the devices, the program that builds them, the firmware files, and [Linux and boot loader for each chip](soc/README.md) | Yes |
| [`gluur/server`](https://github.com/gluur/server) | Server and page in the browser, for all devices | Yes |
| [`gluur/alpine`](https://github.com/gluur/alpine) | System for the NanoKVM, based on Alpine Linux | Yes |
| [`gluur/linux-sg200x`](https://github.com/gluur/linux-sg200x) | Linux 5.10 for the NanoKVM, for versions up to 0.1.0-rc.3 | Yes, archived |
| [`gluur/gluur.github.io`](https://github.com/gluur/gluur.github.io) | Documentation | Yes |

To make an image yourself, see [Building an image](BUILDING.md). For a new device, see [Adding a platform](PLATFORMS.md).

## License

Our own files here are under the [BSD 3-Clause License](LICENSE). The files in `firmware/` have [terms of their own](firmware/README.md). Names of devices belong to their makers.
