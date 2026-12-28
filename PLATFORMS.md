# Adding a platform

The steps and repositories for a new chip or board, in the order that worked for the SG2002 (NanoKVM) and the RV1106 (PicoKVM). The page
[Adding a device](https://gluur.github.io/docs/project/adding-a-device/) says what hardware can run Gluur at all.

## Which repository gets what

| Part | Repository | Licence of our own files |
|---|---|---|
| Boot loader: build scripts, patches, pinned sources | `gluur/gluur`, this one, [`soc/CHIP/boot`](soc/README.md#boot-loaders) | Like the files that the patches change |
| Kernel, drivers, device trees, our own firmware as source | `gluur/gluur`, this one, [`soc/CHIP`](soc/README.md). Older kernels are in `gluur/linux-CHIP` | Patches and drivers like the kernel, GPL-2.0; our build scripts and firmware BSD-3-Clause |
| Image builder and **all** firmware files that an image needs | `gluur/gluur`, this one, for all platforms | BSD-3-Clause; firmware keeps its own |
| Code for the board in the server | `gluur/server`, one crate for each board, `board-NAME` | BSD-3-Clause |
| Pages about the device | `gluur/gluur.github.io` | BSD-3-Clause |

- `CHIP` is the chip, because one boot loader and kernel can serve several boards. An **image** has the name of the device: `picokvm`, or `nanokvm` for
  two models that can share one.
- Say in `soc/CHIP/boot/README.md` on which boards the boot loader was tested.
- Do not make a second image builder or a repository for firmware only.

## Steps

### 1. Find the facts

Write down for each fact where it comes from. Before anything is built, answer:

- What does the chip load first, from which place, and what is preferred: card or built-in storage?
- Which parts have no open version? What is their origin and licence?
- Is there an open driver for the H.264 encoder and for the HDMI input? Did it ever run on this chip?
- How does the original software come back after a mistake? **Without an answer, do not write to the board.**

### 2. Keep the licences apart

GPL code is not copied or translated into the server. Facts about the hardware are fine, code is not. Drivers and patches go to `soc/CHIP`.

### 3. Server first, without a board

1. Build the server for the new processor, linked statically.
2. Run all its tests in a virtual machine with that processor. On 32-bit ARM this found a number that was too small for large pictures; the same
   test passed on a PC.
3. Add the crate `board-NAME`: buttons, power light, display. Test it with simulated pins.

### 4. Kernel

All chips share the version of Linux, the build and the tests. [`soc/README.md`](soc/README.md) says which files a chip adds.

1. Make a device tree and a configuration of our own. Keep our changes as patches, in order.
2. Build it with `soc/build.sh CHIP all`. A warning is an error.
3. Start the kernel in a virtual machine with `soc/test.sh CHIP`, and test each driver as far as that goes.

### 5. Boot loader

1. Pin the source by commit. Read what it writes: nothing may change fuses, and a test card should not write to built-in storage.
2. Build it with a fixed start command and without the vendor's update parts.
3. Build it with `soc/build.sh CHIP boot`, and test it with `soc/test.sh CHIP boot`. The test `boot-fuses` must know the names of the functions in this
   source that write fuses.
4. Compare what we pack ourselves with the output of the vendor's or U-Boot's own tool, byte for byte.

### 6. Image, in this repository

1. Put the firmware in `firmware/CHIP/`, unchanged, with its licence file as `LICENSE.NAME` if it has one. Write the checksums of all files to
   `SHA256SUMS`, and origin (with the commit) and licence to `firmware/README.md`.
2. Copy `tests/example` to `images/DEVICE`, and change the definition. See "The definition" below.
3. As soon as other people can use the image: list its parts in `images/DEVICE/parts.lock`, see [`lib/parts.py`](lib/parts.py) for the words. Write
   what it promises in `images/DEVICE/features`, with a check for each line, as for `nanokvm`. The README must have the same lines.
   Write `images/DEVICE/README.md`: inputs, what is closed, what has run on a real board. Add the image to `README.md` and `BUILDING.md`.
4. Run `tests/library.py`, and `tests/inputs.py INPUTS DEVICE`. They test every definition in the same way. Put cases that only this image can have in
   `images/DEVICE/tests/wrong.py`.
5. Write a start in a virtual machine: `images/DEVICE/tests/start.py`.
6. After a change in `lib/`, build the images of the **other** devices again, and compare them with those from before.

#### The definition

`images/DEVICE/image.py` has two parts. `IMAGE` says what goes in and how the card is divided:

```python
IMAGE = Image(
    title="Gluur SD card image",
    boards=("Some KVM",),
    chip="CHIP",                  # firmware/CHIP
    processor="arm64",            # or riscv64, armv7
    inputs=(
        Input("boot.bin", "the boot loader", starts=b"BOOT", kind="a boot loader", limit=64 * KB),
        Input("server/gluur", "the Gluur server", program=True),
    ),
    firmware=(Firmware("wifi", to="/lib/firmware"),),
    options=("usb-id",),
    disk=(
        Raw("boot loader", start=32 * KB, size=1 * MB),
        Fat("card", number=1, start=2 * MB, size=16 * MB, label="GLUUR"),
    ),
)
```

`assemble(b)` puts it together. It gets everything read and checked:

```python
def assemble(b):
    b.put("boot loader", b.input("boot.bin"))               # fills a Raw
    b.file("card", "gluur", b.input("server/gluur"))        # the next file of a Fat
    b.system.add("/usr/bin/gluur", b.input("server/gluur"), 0o755)   # a file of the system, for a Squash or a ramdisk
```

All words are in [`lib/define.py`](lib/define.py). A definition does not have to do any of this, because the library does it for all images:

- read the inputs, and refuse missing, empty, unknown, too large and wrong files, also programs and kernel modules for another processor or kernel
- check the firmware, and let files in the inputs replace it
- name the image `gluur-DEVICE-VERSION.img`, with the version from the Git tag, and write manifest and checksum
- refuse overlapping parts, private keys, accounts with a password, a USB number for private tests in an image for others, and a shared one in a finished version
- write the parts of an update, if `update=` names them, from the same bytes as the image
- make the partition table, FAT16 and squashfs, always the same from the same inputs, and leave no file after a mistake

If two devices need the same code, move it to `lib/`, like `lib/rockchip.py`.

If the hardware is the same but for some part, and the software cannot find out which one it runs on, make a second image from the first one.
`images/nanokvm-lite` does that: `BASE = define.load("nanokvm")`, a copy of its `IMAGE` with other `boards`, and an `assemble()` that calls the
first one and adds one file. Files that are not in the folder, such as `parts.lock` and those in `card/`, come from the folder of `BASE`. The file
`features` has only the differences: more features, and `-NAME` for one that this image does not have.

One rule is for the definition itself: nobody has to put the card in a computer again after writing it. The first visitor of the page makes the administrator.

### 7. First start on a board

1. Make a copy of everything on the board, and check the copy.
2. Start from a card that keeps everything in memory, with a serial cable. It writes reports to the card.
3. Test in this order: start, network, HDMI input, encoder, USB, buttons, display, restart, a day without a stop.
4. Only then make a system for daily use.

### 8. Publish

Each new public repository is a decision of its own by the owner of the project. Before that:

1. Search **all of the history**, not only the last state, for keys, passwords, addresses, names of machines, home folders and private e-mail addresses. Also
   search the patch files, which can have a `From:` line.
2. Use the no-reply address of GitHub as author.
3. Check that built images and `inputs*/` are ignored. An input folder can hold SSH keys.
4. Let the README say what has run on a real board and what has not, and which parts are not public.
5. Tag with a semantic version: `v0.1.0-dev.1` before a release.
6. Create the repository, push `main` and the tags, clone it to an empty folder and build from the clone.
7. Change the documentation: the tables in **Status** and **Source code**, the page of the device, and `src/data/boards.mjs`.
