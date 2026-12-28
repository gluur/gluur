# Boot loader of the SG200x

This builds `fip.bin`, the first file that an SG2002 reads from the SD card. One file serves the NanoKVM Cube, Lite and PCIe.

    soc/build.sh sg200x boot              # the result is out/sg200x/boot/pkg/fip.bin
    soc/test.sh sg200x boot               # its tests
    soc/test.sh sg200x boot-reproducible  # builds it again, and compares

> [!IMPORTANT]
> Try a new `fip.bin` only with another card beside you: a wrong one can leave the board without any sign of life. Changing the card brings it back.

A newer kernel does not need it: the U-Boot in the original file starts our `boot.sd` too.

## The stages

| Stage | Task | Where | Source | Licence |
|---|---|---|---|---|
| Boot ROM | Loads the first stage from the card | In the chip | Closed, cannot be changed | - |
| First stage (FSBL) | Clocks and memory, then loads the next two | `bl2` in `fip.bin` | [`fsbl`](sources.conf) | See below |
| OpenSBI | Services for the kernel. Stays in the first 512 KB of the memory | `monitor` | [`opensbi`](sources.conf), based on 1.2 | BSD-2-Clause |
| U-Boot 2021.10 | Loads `boot.sd` | `loader_2nd`, packed | [`u-boot`](sources.conf) | GPL-2.0-or-later |

All sources are the versions of scpcom, by commit. We change this:

- No code that writes fuses, see below.
- OpenSBI has only the drivers for this chip, and no suspend to memory.
- U-Boot has no code for a screen, the small display, USB and updates by network. The small display stays dark until Linux runs.
- The files for the board are our own, in [`board`](board): device tree, pins, places in the memory, and the options of U-Boot and OpenSBI.
- No program for the second core, and 75 MB of memory for video. Both are like on the original cards.
- No clock and no name of a machine in the files, so that every build gives the same bytes.

The setup of the memory is C source with tables. The first stage also loads 8 KB of memory settings from `fip.bin`, but uses none of them, so ours
are zeros. Every program in `fip.bin` is built from source. The compiler is a finished program, T-Head's GCC 10.2, checked by its sum.

## Fuses

A fuse can be written once. Some of them make the chip refuse every card without the right signature, **for good**. The makers' versions can write them:

- The first stage does it by itself at each start, if two fuses are not set yet. These only protect the serial number of the chip.
- U-Boot has the commands `efusew` and `efusew_word`. Its code for USB can do it too.

The two patches in [`patches/no-fuses`](patches/no-fuses) remove all of it. The test `boot-fuses` looks for such code in the finished programs, and fails if there is any. It does fail for
`VARIANT=vendor`. The command `mw` of U-Boot can still write any register by hand.

## What the boot loader decides

| Subject | Value |
|---|---|
| Place of `boot.sd` while it loads | `0x81800000`, at most 16 MB |
| Start of the kernel | `0x80200000`, so at most 22 MB unpacked |
| Configuration in `boot.sd` | `config-sg2002_licheervnano_sd`, for all boards |
| Settings | `uEnv.txt` in the first partition: a line `name=value` for each, a zero byte at the end. Nothing is saved |
| Command line of the kernel | From U-Boot. It replaces the one in the device tree |
| Memory | From the device tree of the kernel |
| Serial console | UART0, 115200 baud, on GPIOA16 (send) and GPIOA17 (receive) of the chip. We know of no public page that shows these pins on the boards |
| Watchdog | Off, except after a fatal error in the first stage. U-Boot has no driver for it |

## If it does not start

| What the serial line shows | Likely cause |
|---|---|
| Nothing | The wires, or the file is damaged or not in the first partition |
| `FSBL`, and it stops | Memory. Since November 2026, Sipeed's first stage knows more memory chips than this one, so a newer board may need theirs |
| The first stage, but no U-Boot | OpenSBI or U-Boot was not loaded |
| U-Boot says `Bad Data Hash`, or finds no configuration | `boot.sd` |
| `Starting kernel`, and then nothing | Put `othbootargs=earlycon=sbi riscv.fwsz=0x80000 release loglevel=8` in `uEnv.txt` to see messages |

## Tests

| Test | What it checks |
|---|---|
| `boot-checksum` | `fip.bin` is the one in [`sha256sums`](sha256sums) |
| `boot-format` | Places, sizes and checksums in `fip.bin`. [`fipinfo.py`](../scripts/fipinfo.py) also checks other files |
| `boot-fuses` | No code that writes fuses |
| `boot-vm` | U-Boot starts `boot.sd` with the start commands of this `fip.bin`, takes settings from `uEnv.txt`, and refuses a damaged kernel. It is U-Boot from the same source, but built for QEMU. The first stage and our OpenSBI need the real chip |

The build of the makers' sources gives warnings, 41 at the moment, all in U-Boot. They are in `out/sg200x/boot/*.log`. None stops the build.

## Variants

| Command | What it builds |
|---|---|
| `VARIANT=vendor soc/build.sh sg200x boot` | The same without the patches in `no-fuses`, to compare. **Do not put it on a card**: it can write fuses |
| `VARIANT=mainline soc/build.sh sg200x boot` | U-Boot v2026.10 and OpenSBI v1.9 of their own projects behind our first stage. It has the right form. It looks for `boot.sd` nowhere by itself, and has no logo and no network. The projects have no first stage for this chip |

The result is in `out/sg200x/boot-VARIANT/pkg`.

## Licences

| File | Licence |
|---|---|
| `boot.sh`, the lists and `board` | BSD-3-Clause, like all of our own files. The device tree also GPL-2.0-or-later |
| `patches/0001-opensbi-no-suspend.patch` | BSD-2-Clause, like OpenSBI |
| `patches/no-fuses/0002-u-boot-no-fuse-commands.patch` | GPL-2.0-or-later, like U-Boot |
| `patches/no-fuses/0001-fsbl-never-write-fuses.patch` | Our changes: BSD-3-Clause, as `bl2_opt.c` and `platform.h`. The lines of others keep the terms of their authors |

No source and no finished `fip.bin` of others is in this repository. These source files of the first stage state a licence:

| Files | Licence |
|---|---|
| `bl2_opt.c`, `ddr_suspend.c`, `delay_timer.c`, `mem.c`, `putchar.c`, `tf_printf.c` | BSD-3-Clause, most of them ARM Limited |
| `lz4_all.c`, `xxhash.c` | Yann Collet, the BSD text |
| `LzmaDec.c` | Igor Pavlov, public domain |

- Of the headers in `plat/sg200x`, `platform.h`, `platform_def.h` and `ddr_suspend.h` are BSD-3-Clause.
- Sipeed's copy of the source of scpcom has a licence for the whole: GPL, version 2.
