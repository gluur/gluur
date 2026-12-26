# Adding a platform

The steps and repositories for a new chip or board, in the order that worked for the SG2002 (NanoKVM) and the RV1106 (PicoKVM). The page
[Adding a device](https://gluur.github.io/docs/project/adding-a-device/) says what hardware can run Gluur at all.

## Which repository gets what

| Part | Repository | Licence of our own files |
|---|---|---|
| Boot loader: build scripts, patches, pinned sources | `boot-CHIP`, such as `boot-sg2002` | Like the files that the patches change |
| Kernel, drivers, device trees, our own firmware as source | `linux-CHIP`, such as `linux-sg2002` | Like the kernel, GPL-2.0 |
| Image builder and **all** firmware files that an image needs | `image`, this one, for all platforms | GPL-3.0; firmware keeps its own |
| Code for the board in the server | `server`, one crate for each board, `board-NAME` | BSD-3-Clause |
| Pages about the device | `gluur.github.io` | BSD-3-Clause |

- `CHIP` is the chip, because one boot loader and kernel can serve several boards. The slug of an **image** is a device (`picokvm`) or a family (`sg2002`).
- Make `boot-CHIP` and `linux-CHIP` only when a board has started with them. Until then, they can be one private working folder.
- Do not make a second image builder or a repository for firmware only.

## Steps

### 1. Find the facts

Write down for each fact where it comes from. Before anything is built, answer:

- What does the chip load first, from which place, and what is preferred: card or built-in storage?
- Which parts have no open version? What is their origin and licence?
- Is there an open driver for the H.264 encoder and for the HDMI input? Did it ever run on this chip?
- How does the original software come back after a mistake? **Without an answer, do not write to the board.**

### 2. Keep the licences apart

GPL code is not copied or translated into the server. Facts about the hardware are fine, code is not. Drivers and patches go to `linux-CHIP` and `boot-CHIP`.

### 3. Server first, without a board

1. Build the server for the new processor, linked statically.
2. Run all its tests in a virtual machine with that processor. On 32-bit ARM this found a number that was too small for large pictures; the same
   test passed on a PC.
3. Add the crate `board-NAME`: buttons, power light, display. Test it with simulated pins.

### 4. Kernel

1. Pin the source by version and checksum. Keep our changes as patches, in order.
2. Make a device tree and a configuration of our own.
3. Start the kernel in a virtual machine, and test each driver as far as that goes.

### 5. Boot loader

1. Pin the source by commit. Read what it writes: nothing may change fuses, and a test card should not write to built-in storage.
2. Build it with a fixed start command and without the vendor's update parts.
3. Compare what we pack ourselves with the output of the vendor's or U-Boot's own tool, byte for byte.

### 6. Image, in this repository

1. Put firmware in `firmware/CHIP/`, unchanged, with its licence file if it has one. Add origin (with the commit), licence and SHA-256 to
   `firmware/README.md`. The builder checks the checksum of files that the start needs.
2. Add the platform to the builder: `lib/CHIP.py`, called by `build-image.sh INPUTS DEVICE`. Use `lib/fat16.py`, `lib/ext4.py` and `Inputs` of `lib/image.py`.
3. Keep these rules:
   - The name is `gluur-SLUG-VERSION.img`, with the version from the Git tag.
   - The same inputs give the same image. No clock, no random numbers.
   - A wrong processor, kernel release or size is refused, and no file is left.
   - A USB number for private tests is refused without `private-image`.
   - Nobody has to put the card in a computer again after writing it. The first visitor of the page makes the administrator.
4. Add `SLUG/README.md` and `tests/SLUG.sh`: a good image, the same image twice, every wrong input, and a start in a virtual machine.
5. Build the images of the **other** platforms again, and compare them with those from before the change. They must be the same.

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
