# Kernels and boot loaders

Linux with the drivers and device trees for each chip. All chips use the same build, the same tests and the same version of Linux.
`rv1126-6.1` is a second kernel for one chip, with its maker's older Linux.

> [!WARNING]
> This is in development. The NanoKVM images use Linux 7.3 from here since 0.1.0-rc.4.

| Chip | Boards | State |
|---|---|---|
| [`sg200x`](sg200x/README.md) | NanoKVM Cube, Lite and PCIe | Tested on a NanoKVM Cube and a NanoKVM PCIe on 2026-12-29, and in a virtual machine |
| [`rv1106`](rv1106/README.md) | JetKVM, Luckfox PicoKVM | Tests pass in a virtual machine |
| [`rv1126`](rv1126/README.md) | GL.iNet Comet PoE | Tests pass in a virtual machine |
| [`rv1126-6.1`](rv1126-6.1/README.md) | The same, with Rockchip's Linux 6.1 | Tests pass in a virtual machine |

A chip can also have its [boot loader](#boot-loaders) here.

## Build and test

    soc/build.sh CHIP all        # the result is in out/CHIP/pkg
    soc/test.sh CHIP             # all tests that take minutes
    soc/test.sh CHIP reproducible   # builds it again, and compares

This needs x86-64 Linux with `curl gcc git kmod make patch perl python3 xz-utils` and `libc6-dev`. The compiler, QEMU and the other tools are downloaded
and checked, and nothing is installed. QEMU uses some libraries of Debian 13. `soc/build.sh` without arguments explains the settings.

A warning stops the build. That holds for Linux, our own code, and drivers that we take from others.

## Where things are

| Place | Contents |
|---|---|
| `common/linux/version.lock` | Version and checksum of Linux, for all chips |
| `common/linux/patches/backport` | Patches that a newer Linux has. They go away with an update |
| `common/linux/patches/pending` | Patches that can go to Linux and are useful for everyone |
| `common/boot.sh` | What the boot loaders share |
| `LICENSE.GPL-2.0` | The licence of the files here that say GPL-2.0 |
| `common/` | What all chips share: functions (`lib.sh`), compiler and tools (`tools.lock`), QEMU (`qemu.lock`), tests |
| `CHIP/` | What only this chip has |

Every chip has the same files. Only `soc.sh`, `kernel/defconfig`, `kernel/config` and `kernel/dts` are required:

| File in `CHIP/` | Contents |
|---|---|
| `soc.sh` | Processor, boards, and the stages that only this chip needs |
| `sources.conf`, `downloads.lock` | Other sources by commit, and files by checksum. A source with the name `linux` replaces the common Linux and its patches |
| `kernel/defconfig` | Configuration of the kernel |
| `kernel/config` | The options that our boards need, with the reason. The build checks each one |
| `kernel/NAME.config` | Options for a test only, added with `VARIANT=NAME` |
| `kernel/adapted/` | Patches of others that need other lines around them in this Linux |
| `kernel/patches/` | Changes in Linux that only make sense for this chip |
| `kernel/files/` | Our own new files in Linux, in the same folders as there |
| `kernel/dts/` | Device trees |
| `modules/NAME/` | Our own drivers outside of Linux |
| `modules/patches/` | Our changes in drivers of others |
| `firmware/` | Source of our own firmware |
| `tests/` | Tests that only this chip has |
| `boot/` | The boot loader, if it is ours |

## Tests

A test is a program `tests/NAME.sh` that gets the name of the chip and fails if something is wrong. `soc/test.sh` runs them all at the same time.

| Test | What it checks |
|---|---|
| `config` | Every option in `kernel/config` has its value |
| `dt` | Every device that a device tree turns on has a driver |
| `modules` | The modules fit the kernel, and no file names the machine that built it |
| `reproducible` | A second build in another directory gives the same files |
| `vm` | The kernel starts in QEMU, and a test program loads the drivers. Every device must get its driver, except those on a list with the reason. The chip gives `tests/vm/vm.dts` and `tests/vm/init.c`, and drivers that only the test needs in `tests/vm/NAME/` |

None of them says that something works on a board.

`VM_SHOW=1 soc/test.sh CHIP vm` shows the messages of the kernel while it starts.

## Boot loaders

| Chip | What | State |
|---|---|---|
| [`sg200x`](sg200x/boot/README.md) | `fip.bin`: first stage, OpenSBI, U-Boot | One file for the NanoKVM Cube, Lite and PCIe |
| [`rv1106`](rv1106/boot/README.md) | First stage and U-Boot | Its files have the right form. A test on a device comes next |
| `rv1126`, `rv1126-6.1` | None: the Comet keeps that of its maker | - |

    soc/build.sh CHIP boot              # the result is in out/CHIP/boot/pkg
    soc/test.sh CHIP boot               # all tests of the boot loader that take minutes
    soc/test.sh CHIP boot-reproducible  # builds it again, and compares

A boot loader is built apart from the kernel, and neither needs the other. `all` does not include it. It needs about 2 GB of space. The tools are those
of the kernel, but the compiler is GCC, because these sources are older. Warnings in the sources of others are counted and kept in a log; they do not
stop the build.

| File in `CHIP/boot/` | Contents |
|---|---|
| `boot.sh` | How it is built. `common/boot.sh` says which names it sets |
| `sources.conf` | The sources by commit, with the folders that are needed |
| `downloads.lock` | The compiler, by checksum |
| `patches/` | Our changes, in order |
| `sha256sums` | The files that a build must give. Change it together with the source |

| Test | What it checks |
|---|---|
| `boot-checksum` | The files are those in `sha256sums`, and none names the machine that built it |
| `boot-format` | The chip can read them |
| `boot-fuses` | **No program has code that writes fuses.** Such a write cannot be undone |
| `boot-reproducible` | A second build in another directory gives the same files |
| `boot-screen` | The screens of the small display. Only for `sg200x` |
| `boot-vm` | U-Boot starts a card in QEMU. Only for `sg200x` |

## Adding a chip

1. Make `CHIP/` with the four required files. Take `sg200x` as an example.
2. Run `soc/build.sh CHIP all`, and `soc/test.sh CHIP`.
3. Add `tests/vm.sh`, and tests for what only this chip has.
