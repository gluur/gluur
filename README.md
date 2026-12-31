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

- Shows the screen as H.264 video and sends your keyboard and mouse. It follows the computer to [other screen sizes](https://gluur.github.io/docs/using/screen-keyboard-mouse/#screen-sizes)
- Types a text that you paste, for the keyboard layout of the computer
- Starts the computer from a CD or disk image that you upload
- Presses the power and reset buttons, if you connect them
- Gives each user their own login and permissions, with optional passkeys
- Lets you give each device a name of its own, such as `server-room.local`
- Uses HTTPS only, and needs no cloud service

The table below says what works on which device.

## Devices

| Device | Stage | What works |
|---|---|---|
| [NanoKVM Cube](https://gluur.github.io/docs/hardware/nanokvm-cube/) | **Supported** | Video, keyboard, mouse, virtual drive, screen on the device, and updates. The power and reset buttons were not tried yet |
| [NanoKVM Lite](https://gluur.github.io/docs/hardware/nanokvm-lite/) | **Supported** | Video, keyboard, mouse, virtual drive, and updates. It has no screen and no power control |
| [NanoKVM PCIe](https://gluur.github.io/docs/hardware/nanokvm-pcie/) | **Supported** | Video, keyboard, mouse, virtual drive, screen on the device, reset button, and updates. The power button was not tried yet |
| [Raspberry Pi 4](https://gluur.github.io/docs/hardware/raspberry-pi-4/) | In development | The video encoder and the page. The rest was not tried yet |
| PiKVM [V3](https://gluur.github.io/docs/hardware/pikvm-v3/), [V4 Mini](https://gluur.github.io/docs/hardware/pikvm-v4-mini/), and [V4 Plus](https://gluur.github.io/docs/hardware/pikvm-v4-plus/) | In development | Not tried yet |
| [JetKVM](https://gluur.github.io/docs/hardware/jetkvm/) | In development | Picture, keyboard, virtual drive, and touch screen, on the model with a card slot |
| [Luckfox PicoKVM](https://gluur.github.io/docs/hardware/picokvm/) | In development | Picture, keyboard, mouse, and touch screen |
| [GL.iNet Comet PoE](soc/rv1126/README.md) | In development | Not tried yet. There is a kernel, but no image |

The Cube and the PCIe card share one SD card image. The Lite gets its own, without power control. For the Raspberry Pi and PiKVM, there is a [package](https://github.com/gluur/server/releases) to try. The JetKVM and the PicoKVM share one image too. It has two names, one for each device.

The JetKVM Mini has a microcontroller that cannot run Linux, so Gluur does not work on it.

## Installing on a NanoKVM

You need a microSD card of 4 GB or more.

1. Download the image for your device from [Releases](https://github.com/gluur/gluur/releases), and [check it](BUILDING.md#checking-a-release).
2. Write it to the card. **This erases the card**, so keep the original one, or a copy of it, to go back.
3. Take the power away from the device, and put the card in. Then connect HDMI, USB, and the network.
4. Wait about three minutes, and open `https://gluur.local` in a browser. The browser warns about the certificate, because the device made it itself.
5. Choose a name and a password. **The first visitor becomes the administrator, so do this right away.**

[Setting up a device](https://gluur.github.io/docs/getting-started/setting-up/) explains each step.

Later you can open the card [as a USB drive](images/nanokvm/README.md#the-sd-card-as-a-usb-drive), without taking it out of the device. **Never format it when the computer offers that.**

> [!IMPORTANT]
> Whoever controls the device controls the computer. Do not make the page reachable from the internet. Use a VPN to reach it from outside.

## JetKVM and PicoKVM

Both devices have the same chip, the Rockchip RV1106. The original JetKVM system uses a closed driver for the video encoder. We are building a system for this chip without it.

It runs on a PicoKVM and on the JetKVM with a card slot, with the picture, the keyboard, and the touch screen. The original JetKVM, without a card slot, was not tried yet. These parts are built:

- Server for 32-bit ARM, in `gluur/server`
- Power and reset buttons, through the ATX board of JetKVM
- Linux 7.3 with an open driver for the H.264 encoder, in [`soc/rv1106`](soc/rv1106/README.md)
- Boot loader, in [`soc/rv1106/boot`](soc/rv1106/boot/README.md)
- [Test card for the PicoKVM](images/picokvm-test/README.md)
- [Complete system](images/luckfox-picokvm/README.md), for the built-in storage or a card. The [JetKVM](images/jetkvm/README.md) has the same one
- Reading the HDMI input
- Touch screen

The open encoder driver comes from a [pull request to the NanoKVM-OS project](https://github.com/dormancygrace/NanoKVM-OS/pull/1552).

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

| Repository | Contents |
|---|---|
| [`gluur/gluur`](https://github.com/gluur/gluur) | This one: images for the devices, the program that builds them, the firmware files, and [Linux and boot loader for each chip](soc/README.md) |
| [`gluur/server`](https://github.com/gluur/server) | Server and page in the browser, for all devices |
| [`gluur/alpine`](https://github.com/gluur/alpine) | System for the NanoKVM, JetKVM, and PicoKVM, based on Alpine Linux |
| [`gluur/linux-sg200x`](https://github.com/gluur/linux-sg200x) | Linux 5.10 for the NanoKVM, for versions up to 0.1.0-rc.3. Archived |
| [`gluur/gluur.github.io`](https://github.com/gluur/gluur.github.io) | Documentation |

To make an image yourself, see [Building an image](BUILDING.md). For a new device, see [Adding a platform](PLATFORMS.md).

## License

Our own files here are under the [BSD 3-Clause License](LICENSE). The files in `firmware/` have [terms of their own](firmware/README.md). Names of devices belong to their makers.
