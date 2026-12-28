# Boot loader of the RV1106

This builds the first stage (SPL) and U-Boot for the Luckfox PicoKVM. The JetKVM has the same chip.

    soc/build.sh rv1106 boot              # the result is out/rv1106/boot/pkg
    soc/test.sh rv1106 boot               # its tests
    soc/test.sh rv1106 boot-reproducible  # builds it again, and compares

> [!WARNING]
> This is in development. The form of the files is tested; a test on a device comes next.

## Where it goes

| Place on the card | What | From |
|---|---|---|
| 32 KiB | Header, Rockchip's memory file, first stage | `spl.bin` from here. [`lib/rockchip.py`](../../../lib/rockchip.py) puts them together |
| 8 MiB | U-Boot | `u-boot.itb` from here |
| 16 MiB | FAT16 partition with kernel, device tree and a small system | [`images/picokvm`](../../../images/picokvm/README.md) |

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
- A fixed start command, which loads `zimage`, `board.dtb` and `initrd.gz` from the first partition of the card. `uenv.txt` there can change settings
- No path of the build folder in the files, so that every build gives the same bytes

The start command never uses the storage of the board (eMMC). The first stage and U-Boot do initialise it and may read it. We found no write to it on
this way, but did not check all of U-Boot.

## Tests

| Test | What it checks |
|---|---|
| `boot-checksum` | The files are those in [`sha256sums`](sha256sums), and name no build folder |
| `boot-format` | The first stage fits into the memory of the chip. The form and the checksums of `u-boot.itb` are right, and the start command uses only the card |
| `boot-fuses` | No code that writes fuses |

There is no start in QEMU: this version of U-Boot has no ARM machine of QEMU, and the program for the board needs the chip.

The build of Luckfox's source gives warnings, 43 at the moment. They are in `out/rv1106/boot/build.log`. None stops the build.

## Licences

| File | Licence |
|---|---|
| `patches/`, `gluur.config`, `u-boot.its` | GPL-2.0-or-later, like U-Boot |
| `boot.sh`, the lists and this text | BSD-3-Clause |
