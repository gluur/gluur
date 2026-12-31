# RV1106

Linux for the JetKVM and the Luckfox PicoKVM. See [Kernels](../README.md) for the build, the tests and the folders.

> [!WARNING]
> This is in development. It starts on a PicoKVM; nobody tried it on a JetKVM yet.

## What comes from where

| Part | Origin | Licence |
|---|---|---|
| Processor, SD card and eMMC, USB, GPIO, serial | Linux | GPL-2.0 |
| Clocks, network, camera interface, encoder, scaler, sound, encryption, NPU, temperature, clock and the device tree of the chip | [NanoKVM-OS, pull request 1552](sources.conf): 41 patches. Four of them are for Linux 7.4; `kernel/adapted` has them for 7.3, with the same changes | GPL-2.0 |
| Configuration | The one of NanoKVM-OS, with what our boards need (`kernel/config`) | GPL-2.0 |
| Driver for the RK628 HDMI receiver, which some PicoKVMs have | [Rockchip](https://github.com/rockchip-linux/kernel), adapted, `kernel/patches/0047`, `0051` and `0053` | GPL-2.0 |
| Corrections for the encoder, the camera interface, the touch panel and the USB clock, the choice of the HDMI receiver, and the light for storage | Ours, `kernel/patches` | GPL-2.0 |
| Sound from HDMI still works after the source was silent | Linux 7.4, `../common/linux/patches/backport/0002` | GPL-2.0 |
| Device trees of the JetKVM and the PicoKVM | Ours. Each file names its sources | GPL-2.0 or MIT |
| Commands that start the display | Ours, `firmware/make-st7789v.py` | BSD-3-Clause |

## Display

The JetKVM (240x280) and the PicoKVM (240x240) have an ST7789V on SPI. Linux drives it with `panel-mipi-dbi`, as `/dev/fb0` with 16 bits per pixel. The
kernel writes no text there.

- The module has to be loaded by name, with `modprobe panel-mipi-dbi`. Linux makes no usable alias for this kind of device.
- `gluur,st7789v.bin` in the package belongs into `/lib/firmware`.
- The values for the JetKVM are from `jetkvm/rv1106-system`, those for the PicoKVM from the device tree and the kernel in Luckfox's system 0.1.10.
- The backlight stays dark until a program sets `/sys/class/backlight/backlight/brightness` (0 to 255).

## Tests for this chip

| Test | What it checks |
|---|---|
| `vm` | The kernel starts on a Cortex-A7, all drivers of the chip load and can be removed, and the camera interface makes its video devices |

In the virtual machine, the registers of the chip are plain memory. So this says nothing about the picture, the clocks or the network.
USB, the SD card, DMA, sound and the display do not start there; `tests/vm/init.c` has the reasons.
`tests/vm/parts` is an HDMI input that exists only there, also for the tests of `gluur/server`. Never load it on a device.

`VARIANT=vm soc/build.sh rv1106 all` builds a kernel with a few more options, for the tests of `gluur/server` in a virtual machine.

## Before the first start on a JetKVM

- **Voltage of the processor.** On the JetKVM all rates get 0.95 V, up to 1104 MHz. JetKVM's device tree starts with that value, and Rockchip's table
  for the chip allows 0.85 to 1.0 V at these rates. Whether the open PWM driver sets the same voltage for the same numbers is **open**. Compare it with
  the original kernel (`/sys/class/regulator`) first.
- **eMMC** of the JetKVM runs at 52 MHz at most, the careful choice.
- The EEPROM of the JetKVM is read-only here, because we do not know what is in it.
- **Display.** The picture, its direction, the colours, the backlight and the touch panel work on a PicoKVM. The JetKVM was not tried yet.
- The boot loader is in [`boot`](boot/README.md).
