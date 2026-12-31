# Boot loader of the RV1106

This builds the first stage (SPL) and U-Boot for the Luckfox PicoKVM and the JetKVM, which have the same chip.

    soc/build.sh rv1106 boot              # the result is out/rv1106/boot/pkg
    soc/test.sh rv1106 boot               # its tests
    soc/test.sh rv1106 boot-reproducible  # builds it again, and compares
    soc/build.sh rv1106 boot-source       # an archive with its complete source
    soc/test.sh rv1106 boot-source        # builds it from that archive, and compares

> [!WARNING]
> This is in development. It starts on a PicoKVM; nobody tried it on a JetKVM yet.

## Where it goes

| Place on the card or eMMC | What | From |
|---|---|---|
| 32 KiB | Header, Rockchip's memory file, first stage | `spl.bin` from here. [`lib/rockchip.py`](../../../lib/rockchip.py) puts them together |
| 8 MiB | U-Boot | `u-boot.itb` from here |
| Nowhere, only in memory | The helper for installing over USB | `usb.bin` from here |
| 16 MiB | FAT16 partition with `uenv.txt`, or with the whole test system | [`images/picokvm`](../../../images/picokvm/README.md), [`images/picokvm-test`](../../../images/picokvm-test/README.md) |

Rockchip's memory file is closed. It is in [`firmware/rv1106`](../../../firmware/README.md).

## Why this U-Boot

The U-Boot of the project itself has no RV1106. NanoKVM-OS has patches for it, but by its own words they never ran. Luckfox's version, by commit in
[`sources.conf`](sources.conf), is the one that these boards come with, so there are fewer unknowns for the first start. The standard one is the
better choice later.

What we change:

- No code that writes fuses. The first stage of Luckfox has a driver that can write them. This build only
  read with it whether secure boot is on, and we leave it out. On a chip with secure boot, this boot loader is of no use anyway: it has no signature.
  Signatures and rollback protection of the first stage must stay off, because they write fuses
- No OP-TEE: Linux runs in the secure state, as the kernel patches expect
- No A/B systems, and a normal partition table
- It stays with the storage that the chip started from, the eMMC of the board or a card. The first stage of Luckfox always looks for U-Boot on the
  card first, so a card with data could stop a system on the eMMC from starting. If there is no U-Boot where the chip started, it still looks on the others
- A fixed start command, which reads `uenv.txt` from the first partition of that storage. If the file has a command `gluur_go`, that runs: it chooses
  one of two systems. Without it, `zimage`, `board.dtb` and `initrd.gz` from that partition start, which is the test card
- `env import`, `env export` and `test` work as in later versions of U-Boot, because the commands that choose the system need that
- A damaged kernel is refused. This version only said that the checksum was wrong, and started it anyway
- No path of the build folder in the files, so that every build gives the same bytes

After a start from a card, the start command does not use the eMMC, and Linux gets it switched off. So the original system there is safe from our Linux.
The first stage and U-Boot do initialise it and may read it. We found no write to it on this way, but did not check all of U-Boot. After a start from the
eMMC, U-Boot switches it on in the device tree for Linux. Linux finds `gluur.storage=0` (eMMC) or `1` (card) in its command line.

The chip looks at the eMMC first. On a PicoKVM with the original system on its eMMC, that first stage finds our U-Boot on the card and starts it.

`bootm` of this version has two traps, which `card/uenv.txt` of the images avoids:

- With only one argument, code of Rockchip takes over, which does not know the name of a configuration after the `#`. A `-` for "no ramdisk" prevents that.
- The device tree stays where it is in the package, unless `fdt_high` has an address. Linux wants an address divisible by 8 and stops without a word otherwise.

## The picture at the start

U-Boot shows a picture on the display with colours, before Linux runs. [`gluur-screen.dtsi`](board/gluur-screen.dtsi) has one node for each board. `uenv.txt`
of the images names the board. The test card has no such file: there, the start command loads the device tree for Linux first, and its `compatible` says
which board this is. On any other board, U-Boot touches no pin.

| Command | What it does |
|---|---|
| `gluur board` | Sets `gluur_board` to `jetkvm` if the touch panel of a JetKVM answers. Otherwise the name from `uenv.txt` stays |
| `gluur show BOARD SCREEN` | Puts a picture into the panel, still dark: `starting`, `trial`, `other` or `nothing`. `BOARD` is `picokvm`, `jetkvm`, or the address of a device tree for Linux |
| `gluur light` | The next step to the light. The panel needs two waits of 120 ms, and the start command loads files in that time |
| `gluur light now` | The same, but it waits for the light |
| `gluur failed BOARD` | The picture for "No system found", and light |

The picture adds about 33 ms to the start of a PicoKVM and 63 ms to that of a JetKVM, by calculation. A display that does not work never stops the start.
Linux leaves the panel and its light alone until it loads the drivers for them. They switch the light off and reset the panel, so our system loads them only
right before the server starts.

`pictures.bin` comes from `cargo run -p gluur-screen --example boot_pictures -- start pictures.bin` in the `gluur/server` repository, and `usb-pictures.bin` with `usb` in place of `start`. That program is not public yet. The letters in the pictures are Inter.

It works on a PicoKVM. Nobody tried it on a JetKVM.

## Installing over USB

The [install page](https://gluur.github.io/install/) uses this. We installed a PicoKVM with it, from Chrome on a Mac.

With BOOT held while it gets power, the chip waits on USB for two programs: Rockchip's memory file, and a helper that can read and write the storage.
`usb.bin` is our helper. It is the same U-Boot with other options ([`usb.config`](usb.config)) and starts from memory only. It does this:

- It lights the display and says "Connected", then "Installing" or "Checking" with a bar
- Its name on USB is "Gluur PicoKVM" or "Gluur JetKVM"
- It does what the computer asks, with the commands of Rockchip's helper, and writes nothing by itself
- It reaches only the eMMC of the board. A memory card stays switched off
- It has no commands for keys, and no code for fuses

It cannot find out which board it runs on. The program on the computer writes that into the file before it sends it, right behind the 16 bytes
`GLUUR-USB-BOARD:`:

| Bytes | What |
|---|---|
| 16 | `picokvm` or `jetkvm`, then zeros. All zeros: no display is touched |
| 4 | Size of the image in sectors of 512 bytes, little-endian, for the bar. Zero: no bar |

## Tests

| Test | What it checks |
|---|---|
| `boot-checksum` | The files are those in [`sha256sums`](sha256sums), and name no build folder |
| `boot-format` | The first stage fits into the memory of the chip. The form and the checksums of `u-boot.itb` are right, and it all stays with the storage that the chip started from |
| `boot-format`, for the helper | There is an empty place for the board, a memory card is off, and the displays have the pins, clock and light of Linux |
| `boot-fuses` | No code that writes fuses |
| `boot-screen` | The pictures on a panel made of software, which checks the order and the waiting times. Also with damaged pictures. The pins, the SPI controller and the light are not in it: they need the board |

The program for the board needs the chip, so it cannot start in QEMU. [`images/picokvm/tests/uboot.sh`](../../../images/picokvm/tests/uboot.sh) builds the same
source with the same commands for a machine that QEMU has, and `uboot.py` beside it tries every state of the mark with it.

The build of Luckfox's source gives warnings, 43 at the moment. They are in `out/rv1106/boot/build.log`. None stops the build.

## Licences

| File | Licence |
|---|---|
| `patches/`, `gluur.config`, `usb.config`, `u-boot.its` | GPL-2.0-or-later, like U-Boot |
| `board/gluur-screen.dtsi`, `board/gluur-usb.dts` | GPL-2.0-or-later or BSD-3-Clause |
| `boot.sh`, the rest of `board`, the lists and this text | BSD-3-Clause |
