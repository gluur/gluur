# SG200x

Linux for the NanoKVM Cube, Lite and PCIe, with an SG2002. See [Kernels](../README.md) for the build, the tests and the folders.

> [!WARNING]
> This is in development, and tested in a virtual machine. The NanoKVM images use Linux 5.10.

## What comes from where

| Part | Origin | Licence |
|---|---|---|
| Processor, clocks, pins, GPIO, I²C, serial, SD card, network, USB, watchdog | Linux, with nine small changes in `kernel/patches` | GPL-2.0 |
| eFuses (read only), temperature, network PHY, memory for video | Ours, `kernel/files/drivers/soc/gluur`. The settings of the PHY and of the sensor come from Sophgo's Linux 5.10 | GPL-2.0 |
| Device trees | Ours | GPL-2.0 or MIT |
| Capture, scaling, encoder | [Sophgo's drivers](sources.conf), as published by scpcom, with our changes in `modules/patches` | GPL-2.0 |
| Wi-Fi, for boards that have it | [The drivers of the makers](sources.conf), in the same place, with our changes. The driver for the RTL8733BS has firmware of the chip inside, without source | GPL-2.0 |
| Encryption for WebRTC, `nk_srtp` | Ours | GPL-2.0 |
| Firmware of the H.264 encoder | Ours, `firmware/coda980` | BSD-3-Clause |

[NanoKVM-OS](https://github.com/dormancygrace/NanoKVM-OS) was read as a reference. No patch comes from it.

## Watchdog

> [!IMPORTANT]
> A system with this kernel needs a program that opens `/dev/watchdog` within 180 seconds and feeds it. Without one, the board restarts again and again.

The first instructions of the kernel start the watchdog of the chip with its longest time, 86 seconds. The driver feeds it for up to 180 seconds. After that, only a program can:

- It opens `/dev/watchdog`, keeps it open, and writes to it at least once every 30 seconds.
- If it ends without a word, the board restarts.
- If it writes `V` and closes the file, the watchdog stops.

The limit can be changed with `watchdog.open_timeout=SECONDS` on the command line of the kernel; 0 means no limit. The watchdog also stays on while the board restarts, but not after a halt.

## Kernel file

U-Boot on the cards starts `boot.sd`, a FIT image with the kernel, one device tree and a small ramdisk. The test `bootsd` checks what U-Boot needs:
the load address, the name of the configuration, the checksums, and that the kernel ends below the place where `boot.sd` itself is loaded.

## Tests for this chip

| Test | What it checks |
|---|---|
| `abi` | Numbers and sizes of the driver calls are those that `gluur/server` uses |
| `bootsd` | U-Boot can start `boot.sd` |
| `firmware` | The encoder firmware is the one in the images |
| `isa` | No instruction that the C906 core does not have |
| `watchdog` | It is started first, and fed only until the limit if no program opens it |
| `vm` | The drivers load, take the calls of the server up to a running video input, give everything back, and can be removed |

In the virtual machine, the registers of the chip are plain memory. So no picture arrives there, and no interrupt.

For the first starts on a test card without a serial line, see `tests/trial/README.md`.
