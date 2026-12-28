# Building an image

Puts the boot loader, kernel, system, server and firmware together into one image for the SD card of a KVM device. This page is for
people who want to build an image themselves. The [main page](README.md) says what Gluur is.

> [!WARNING]
> This is in development. The system 0.1.0-rc.4 was tested on a NanoKVM PCIe on 2026-12-28.

| Image | Boards | What it is |
|---|---|---|
| [`nanokvm`](images/nanokvm/README.md) | NanoKVM Cube and PCIe | Complete system |
| [`nanokvm-lite`](images/nanokvm-lite/README.md) | NanoKVM Lite | The same system, without power control and display |
| [`picokvm`](images/picokvm/README.md) | Luckfox PicoKVM | Card for the first tests |

An image has everything that the board needs to start, show video and use the network, also closed parts if there is nothing else. What we
wrote ourselves comes first. The page of each image says what is ours and what is closed.

## Running the builder

    ./build-image.sh INPUTS DEVICE

`DEVICE` is a name from the first column. `INPUTS` is a folder with the files that are built elsewhere:

    ./build-image.sh --list              # all images
    ./build-image.sh --inputs nanokvm    # what INPUTS holds for one of them

This writes `out/gluur-DEVICE-VERSION.img`, and beside it the same name with `.sha256` and `.manifest.txt`.

- `VERSION` comes from the semantic version tag in Git: `v0.1.0`, or `v0.1.0-dev.3` before a release. After the tag, the number of commits and
  the commit are added: `0.1.0-dev.3+1.g1a2b3c4`, and `.dirty` at the end if there are changes that are not committed. The server has the same rule.
- It needs Python 3.9 and nothing else. It needs no root rights and mounts nothing.
- The same inputs give the same image, byte for byte, with the same version of liblzma.
- `images/DEVICE/parts.lock`, if there is one, lists each part with version, commit, checksum and origin. The builder refuses other files.
  With `--unlocked` it takes them, but the version then ends in `.unlocked`, and the manifest says that the image is no release. An image
  names the versions of its parts in its manifest. [`tools/parts.py`](tools/parts.py) shows, changes and fetches the parts.
- A wrong or unknown file in `INPUTS` ends the build with a reason, and leaves no image.

## Layout

| Folder | Contents |
|---|---|
| `images/DEVICE/` | One folder for each image: definition (`image.py`), page, own files, own tests. An image that is made from another one has only the differences |
| `firmware/CHIP/` | [All firmware files](firmware/README.md), with origin and checksums. By chip, because boards with one chip share them |
| `soc/` | [Linux and the drivers](soc/README.md) for each chip, with one build and one set of tests for all |
| `tools/` | The list of parts, and the way of a kernel into the inputs |
| `lib/` | What all images share: reading and checking inputs, version, manifest, partitions, file systems |
| `tests/` | Tests for the library and for every image, and a small example |

To add a device, see [Adding a platform](PLATFORMS.md).

## Tests

    tests/library.py                  # the library and all definitions; needs no inputs
    tests/inputs.py INPUTS DEVICE     # the same image twice, and wrong inputs

Each image has a test of its own that starts it in a virtual machine. That proves nothing about the boot loader and the hardware.

## Licence

BSD-3-Clause, see `LICENSE`. Two parts are not covered by it: the files in `firmware/`, see [`firmware/README.md`](firmware/README.md), and code and
patches for Linux in `soc/`, which are GPL-2.0 as each file says, with the full text in
[`soc/LICENSE.GPL-2.0`](soc/LICENSE.GPL-2.0).
