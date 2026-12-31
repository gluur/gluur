# Boot loader of the SG200x

This builds `fip.bin`, the first file that an SG2002 reads from the SD card. One file serves the NanoKVM Cube, Lite and PCIe.
The [tests](#tests) say what was checked.

    soc/build.sh sg200x boot              # the result is out/sg200x/boot/pkg/fip.bin
    soc/test.sh sg200x boot               # its tests
    soc/test.sh sg200x boot-reproducible  # builds it again, and compares
    soc/build.sh sg200x boot-source       # an archive with its complete source
    soc/test.sh sg200x boot-source        # builds it from that archive, and compares

> [!IMPORTANT]
> Try a new `fip.bin` only with another card beside you: a wrong one can leave the board without any sign of life. Changing the card brings it back.

The finished file is in [`firmware/sg2002`](../../../firmware/README.md), and the SD card images take it from there. An update of a device never
changes it. Our kernels also start with the U-Boot of the original cards.

## The stages

| Stage | Task | Where | Source | Licence |
|---|---|---|---|---|
| Boot ROM | Loads the first stage from the card | In the chip | Closed, cannot be changed | - |
| First stage (FSBL) | Clocks and memory, then loads the next two | `bl2` in `fip.bin` | [`fsbl`](sources.conf), by Sophgo | GPL-2.0-or-later |
| OpenSBI | Services for the kernel. Stays in the first 256 KB of the memory | `monitor` | [`opensbi`](sources.conf), based on 1.2 | BSD-2-Clause |
| U-Boot 2021.10 | Loads `boot.sd` | `loader_2nd`, packed | [`u-boot`](sources.conf) | GPL-2.0-or-later |

The first stage is Sophgo's, the other two are the versions of scpcom. All are named by commit. We change this:

- No code that writes fuses, see below.
- OpenSBI has only the drivers for this chip, and no suspend to memory.
- U-Boot has a command of our own, `gluur`: the small display, the button, and the SD card as a USB drive. See below. There is no fastboot, and no code for a screen.
- U-Boot has no network. It only switches on the network chip inside the SG2002, and Linux sets up the rest and gives it its address.
- The files for the board are our own, in [`board`](board): device tree, pins, places in the memory, and the options of U-Boot and OpenSBI.
- No program for the second core, and 75 MB of memory for video. Both are like on the original cards.
- No clock and no name of a machine in the files, so that every build gives the same bytes.

The setup of the memory is C source with tables. Every program in `fip.bin` is built from source. The compiler is a finished program, T-Head's GCC 10.2, checked by its sum.

## Fuses

A fuse can be written once. Some of them make the chip refuse every card without the right signature, **for good**. The makers' versions can write them:

- The first stage does it by itself at each start, if two fuses are not set yet. These only protect the serial number of the chip.
- U-Boot has the commands `efusew` and `efusew_word`. Its code for USB can do it too.

The two patches in [`patches/no-fuses`](patches/no-fuses) remove all of it. The test `boot-fuses` looks for such code in the finished programs, and fails if there is any. It does fail for
`VARIANT=vendor`. The command `mw` of U-Boot can still write any register by hand.

## Display, button and USB drive

`uEnv.txt` of the image uses these commands. An older `fip.bin` answers `Unknown command` and starts as before.

| Command | What it does |
|---|---|
| `gluur find` | Looks for the display, and puts `cube`, `pcie` or `none` into `gluur_screen` |
| `gluur show DISPLAY SCREEN` | Draws a screen: `starting`, `trial`, `previous`, `other`, `nothing`, `hold`, `release` or `drive` |
| `gluur button DISPLAY` | True if the button was held for 3 seconds, and then let go within a minute. Without a press it takes no time |
| `gluur drive DISPLAY` | Gives the whole SD card to the computer on the USB port, to read and to write. The device restarts after an eject, or after some time without use |

`DISPLAY` is `cube` (128x64) or `pcie` (64x32). With any other name no pin is touched.

The search asks the same questions as the system does later, in the same order. They are only an address on the I2C lines, without a command:

1. Is there a display at 0x3D on the lines of the first series ("alpha")? Then the board is one of those, and gets no picture. The data line of the later
   boards goes to the reset button of the attached computer there, so it is not touched. On the later boards the lines of the alpha go to the Wi-Fi chip.
   So U-Boot asks at its very start, while that chip is off for 60 ms anyway.
2. On the lines of the later boards: 0x3D is the Cube, 0x3C the PCIe. If nobody answers, there is no display.

If the display of an alpha board is broken, U-Boot takes it for a later one, as the system does. The line to the reset button is then pulled low for some
microseconds, and low is the level that lets go of the button. U-Boot never drives it high.

The search takes 0.8 ms in all. A display that does not answer costs less than 0.2 ms, one that does about 40 ms,
by calculation from the waits in the code.

The screens are drawn by [`soc/common/boot-screen`](../../common/boot-screen), and [`board/screen.c`](board/screen.c) sends them to the display.

The USB drive changes nothing on the card by itself. Its name on USB is "Gluur SD card".

The drive counts as used while the computer reads or writes. `gluur_idle` says after how many minutes without use it closes:

| `gluur_idle` | The drive closes |
|---|---|
| `1`, `5`, `15` or `60` | After so many minutes without use |
| `0` | Never by itself. An eject, Ctrl-C on the serial line and power-off still end it |
| Not set, or anything else | After 5 minutes without use |

The serial line says the time when the drive opens, and why it closed.

When a computer has found the drive, the serial line says `gluur: the computer found the drive`. The lines that begin with `gluur: usb` show registers of
the clocks, the PHY and the controller: before the drive opens, right after that, 5 and 10 seconds later, and
2 seconds after the computer has found it, up to 5 times. They are for the case that no computer finds it.

> [!WARNING]
> The computer can read and write the whole card. Windows or macOS may offer to format or initialize the parts that they cannot read. **Always say no**: it erases the system or
> your settings.

What was tried:

| Part | Result |
|---|---|
| Search and picture | The right display was found, and shows the picture before Linux starts. Seen: "starting", the USB drive, and "trying the new version" |
| USB drive, asked for with the file, after a restart and after a start from power-off, with a Mac | Found. 20 MB written and read back without a difference, more than 400 times. After the eject the device started normally |
| Cable pulled three times while the Mac read, for 9 to 92 seconds | The disk came back each time, and all data was right |
| Button, held at a start from power-off | The drive opened, and a computer found it. After letting go too early, the device started normally |
| Drive without use, with `gluur_idle` at `1` and `5` | It closed after that time, and the device restarted |

[The table of tests](#tests) says what is checked without a device.

## What the boot loader decides

| Subject | Value |
|---|---|
| Place of `boot.sd` while it loads | `0x81800000`, at most 16 MB |
| Start of the kernel | As `boot.sd` says. Ours: [a small program](../README.md#kernel-file) at `0x82800000`, which unpacks Linux to `0x80200000`, so at most 22 MB |
| Configuration in `boot.sd` | `config-sg2002_licheervnano_sd`, for all boards |
| Settings | `uEnv.txt` in the first partition: a line `name=value` for each, a zero byte at the end. Nothing is saved |
| Command line of the kernel | From U-Boot. It replaces the one in the device tree |
| Memory | From the device tree of the kernel |
| Serial console | UART1, 115200 baud, on GPIOA19 (send) and GPIOA18 (receive) of the chip. The program in the chip itself writes to UART0, on GPIOA16. U-Boot does not wait for a key |
| Watchdog | Off, except after a fatal error in the first stage. U-Boot has no driver for it |

## If it does not start

| What the serial line shows | Likely cause |
|---|---|
| Nothing | The wires, or the file is damaged or not in the first partition |
| `FSBL`, and it stops | Memory. The lines before it name the kind of memory that was found |
| The first stage, but no U-Boot | OpenSBI or U-Boot was not loaded |
| U-Boot says `Bad Data Hash`, or finds no configuration | `boot.sd` |
| `Starting kernel`, and then nothing | `uEnv.txt` needs the lines `consoledev=ttyS1` and `othbootargs=earlycon=sbi riscv.fwsz=0x80000 release loglevel=6`; with 8 in place of 6 Linux shows every message |

## Tests

| Test | What it checks |
|---|---|
| `boot-checksum` | `fip.bin` is the one in [`sha256sums`](sha256sums) |
| `boot-format` | Places, sizes and checksums in `fip.bin`. [`fipinfo.py`](../scripts/fipinfo.py) also checks other files |
| `boot-fuses` | No code that writes fuses |
| `boot-screen` | The screens on a display made of software, which checks every signal: the pictures, the time, and a display that is missing, broken or stops. The pictures are in `out/sg200x/boot/screens` |
| `boot-vm` | U-Boot starts `boot.sd` with the start commands of this `fip.bin`, takes settings from `uEnv.txt`, and refuses a damaged kernel. If the kernel is built, it also starts that one. It is U-Boot from the same source, but built for QEMU. It also runs `uEnv.txt` of the image, with every way to the USB drive, each time without use, and a card that takes no writes. The USB drive itself is not in it. The first stage and our OpenSBI need the real chip |

The build of the makers' sources gives warnings, 39 at the moment, all in U-Boot. They are in `out/sg200x/boot/*.log`. None stops the build.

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
| `patches/0003-u-boot-usb-drive.patch`, `0004-u-boot-usb-reset.patch`, `0005-u-boot-usb-again.patch`, `patches/no-fuses/0002-u-boot-no-fuse-commands.patch` | GPL-2.0-or-later, like U-Boot |
| `patches/no-fuses/0001-fsbl-never-write-fuses.patch` | GPL-2.0-or-later, like the first stage |

No source and no finished `fip.bin` of others is in this repository. A finished `fip.bin` contains programs under the GPL: who gives it to others also
gives them the complete source, with our patches and these scripts. `soc/build.sh sg200x boot-source` makes the archive for that, which goes
beside every release. The first stage also has parts with other terms:

| Files | Licence |
|---|---|
| Parts of Arm's Trusted Firmware | BSD-3-Clause |
| The C library headers | BSD, from FreeBSD and the University of California |
| `lz4_all.c`, `xxhash.c` | BSD-2-Clause, Yann Collet |
| `LzmaDec.c` | Public domain, Igor Pavlov |
