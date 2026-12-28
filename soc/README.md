# Kernels

Linux with the drivers and device trees for each chip. All chips use the same build and the same tests, and all but the RV1126B the same version of
Linux.

> [!WARNING]
> This is in development, and tested in a virtual machine. The NanoKVM images use Linux 5.10 from
> `gluur/linux-sg200x`.

| Chip | Boards | State |
|---|---|---|
| [`sg200x`](sg200x/README.md) | NanoKVM Cube, Lite and PCIe | Tests pass in a virtual machine |
| [`rv1106`](rv1106/README.md) | JetKVM, Luckfox PicoKVM | Tests pass in a virtual machine |
| [`rv1126`](rv1126/README.md) | GL.iNet Comet PoE, with Rockchip's Linux 6.1 | Tests pass in a virtual machine |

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

## Adding a chip

1. Make `CHIP/` with the four required files. Take `sg200x` as an example.
2. Run `soc/build.sh CHIP all`, and `soc/test.sh CHIP`.
3. Add `tests/vm.sh`, and tests for what only this chip has.
