# SG200x

Linux for the NanoKVM Cube, Lite and PCIe, with an SG2002. See [Kernels](../README.md) for the build, the tests and the folders.

> [!WARNING]
> This is in development. The NanoKVM images use it since 0.1.0-rc.4. Wi-Fi was not tried with it yet.

## What comes from where

| Part | Origin | Licence |
|---|---|---|
| Processor, clocks, pins, GPIO, I²C, serial, SD card, network, USB, watchdog | Linux, with small changes in `kernel/patches` | GPL-2.0 |
| eFuses (read only), temperature, network PHY, memory for video | Ours, `kernel/files/drivers/soc/gluur`. The settings of the PHY and of the sensor come from Sophgo's Linux 5.10 | GPL-2.0 |
| Device trees | Ours | GPL-2.0 or MIT |
| Capture, scaling, encoder | [Sophgo's drivers](sources.conf), as published by scpcom, with our changes in `modules/patches` | GPL-2.0 |
| Wi-Fi, for boards that have it | [The drivers of the makers](sources.conf), in the same place, with our changes. The driver for the RTL8733BS has firmware of the chip inside, without source | GPL-2.0 |
| Encryption for WebRTC, `nk_srtp` | Ours | GPL-2.0 |
| Firmware of the H.264 encoder | Ours, `firmware/coda980` | BSD-3-Clause |

[NanoKVM-OS](https://github.com/dormancygrace/NanoKVM-OS) was read as a reference. No patch comes from it.

The kernel's own code is read-only, and its data cannot run (`CONFIG_STRICT_KERNEL_RWX`).

## Watchdog

> [!IMPORTANT]
> A system with this kernel needs a program that opens `/dev/watchdog` within 180 seconds and feeds it. Without one, the board restarts again and again.

The first instructions of the kernel start the watchdog of the chip with its longest time, 86 seconds. The driver feeds it for up to 180 seconds. After that, only a program can:

- It opens `/dev/watchdog`, keeps it open, and writes to it at least once every 30 seconds.
- If it ends without a word, the board restarts.
- If it writes `V` and closes the file, the watchdog stops.

The limit can be changed with `watchdog.open_timeout=SECONDS` on the command line of the kernel; 0 means no limit. The watchdog also stays on while the board restarts, but not after a halt.

## Messages of the start before

After a crash or a hang, the last messages of the kernel are in `/sys/fs/pstore` at the next start, if the power stayed on:

- `dmesg-ramoops-0`: all messages before a crash of the kernel, up to 128 KB. That does not depend on `loglevel`.
- `console-ramoops-0`: what went to the console, up to 256 KB. This is all there is after a hang. It has what `loglevel` lets through. The images set 6, in `uEnv.txt`: warnings and the main messages.

They are in half a megabyte from `0x8ff00000`, which Linux does not use for anything else. A restart can damage a few kilobytes in it; the rest stays readable. Mount it with `mount -t pstore pstore /sys/fs/pstore`.

## Kernel file

U-Boot on the cards starts `boot.sd`, a FIT image with the kernel, one device tree and a small ramdisk. The test `bootsd` checks what U-Boot needs:
the load address, the name of the configuration, the checksums, and that the unpacked kernel ends below the place where `boot.sd` itself is loaded.

The kernel is packed with LZ4. That makes it 5 MB in place of 13 MB. U-Boot on the cards cannot unpack LZ4, and an update does not replace U-Boot.
So a small program in front of the kernel does it: [`loader`](loader/loader.S). For U-Boot it is the kernel itself, not packed:

1. U-Boot puts it at `0x82800000`, behind `boot.sd`, and starts it.
2. It starts the watchdog, so that the board restarts if anything goes wrong.
3. It unpacks Linux to `0x80200000`, and starts it with what U-Boot gave.

To take Linux out of a `boot.sd` again, use `unpack` in [`lib/kernel_file.py`](../../lib/kernel_file.py).

## For an image

`soc/build.sh sg200x all` leaves everything that an image needs in `out/sg200x/pkg`, or in `$WORK/pkg`. These names stay the same:

| File | What | Licence |
|---|---|---|
| `boot.sd` | The kernel, for partition 5 or 6 of the card. One file for the Cube, Lite and PCIe | GPL-2.0, device tree GPL-2.0 or MIT, loader BSD-3-Clause |
| `lib/modules/VERSION/` | All modules, with the lists of `depmod`. The drivers of Sophgo and the makers, and `nk_srtp`, are in `extra/`. They fit only the `boot.sd` beside them | GPL-2.0 |
| `coda980.bin` | Firmware of the H.264 encoder, for `/usr/share/fw_vcodec` | BSD-3-Clause |
| `licenses/` | The texts of both licences | |
| `config`, `System.map` | To look things up. Not for the card | GPL-2.0 |
| `Image`, `*.dtb` | The parts of `boot.sd`, for other boot loaders | GPL-2.0 |
| `SHA256SUMS` | Checksums of all these files | |

VERSION is the only name in `lib/modules`. Take all files from one build, after `(cd pkg && sha256sum -c SHA256SUMS)`. An image that is given to others
must say from which commit of this repository they come: that is where the source is. The test `package` checks the list above.

Firmware for Wi-Fi chips is not in it. That is in `firmware/sg2002`.

## Tests for this chip

| Test | What it checks |
|---|---|
| `abi` | Numbers and sizes of the driver calls are those that `gluur/server` uses |
| `bootsd` | U-Boot can start `boot.sd`, and the kernel in it is `Image` |
| `loader` | It unpacks the kernel right, refuses damaged data, and never reads or writes outside its places |
| `firmware` | The encoder firmware is the one in the images |
| `trial` | A kernel that crashes restarts, and the next one finds its messages |
| `package` | The files for an image are there, and the checksums fit |
| `isa` | No instruction that the C906 core does not have |
| `watchdog` | It is started first, and fed only until the limit if no program opens it |
| `vm` | The drivers load, take the calls of the server up to a running video input, give everything back, and can be removed |

In the virtual machine, the registers of the chip are plain memory. So no picture arrives there, and no interrupt.

For the first starts on a test card without a serial line, see `tests/trial/README.md`.
