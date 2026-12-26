# Gluur SD card image

Puts the boot loader, kernel, system, server and firmware together into one image
for the SD card of a KVM board. It is a part of [Gluur](https://gluur.github.io), open
source software to see and control a computer from a browser.

> [!WARNING]
> No image from this repository has started on a real board yet. Keep the card that
> works now as the way back. The server and the Alpine system are not public yet, so
> you cannot make a complete image from public parts only.

| Device | Boards | State |
|---|---|---|
| `sg2002` | NanoKVM Cube, Lite and PCIe | Complete system. This page is about it |
| `picokvm` | Luckfox PicoKVM (RV1106) | Card for the first tests. See [`picokvm/README.md`](picokvm/README.md) |

- [`firmware/`](firmware/README.md): all firmware files that the images need, with their origin
- [Adding a platform](PLATFORMS.md): the steps and repositories for a new chip or board

## Open where we can, complete in any case

An image has everything that the board needs to start, show video and use the network, also closed parts if there is nothing else.
What we wrote ourselves comes first:

| Part of the NanoKVM image | Origin |
|---|---|
| Server, with the library that controls capture and encoding | **Ours** |
| H.264 encoder firmware, `coda980.bin` | **Ours**, in place of the original |
| Driver for encrypted video, `nk_srtp` | **Ours** |
| Kernel, other drivers, boot loader, Alpine | Open source, with our fixes |
| H.265 encoder firmware, Wi-Fi and Bluetooth firmware | Closed, from the makers |

For the PicoKVM, only the file that sets up the memory is closed.

## Building an image

    ./build-image.sh INPUTS sg2002

This writes `out/gluur-sg2002-0.1.0.img`, and beside it the same name with
`.sha256` and `.manifest.txt`. The name is `gluur-DEVICE-VERSION.img`:

- `DEVICE` is the slug of a device or of a family of devices. `sg2002` is for all
  boards with that chip.
- `VERSION` comes from the semantic version tag in Git: `v0.1.0`, or
  `v0.1.0-dev.3` before a release. After the tag, the number of commits and the
  commit are added: `0.1.0-dev.3+1.g1a2b3c4`, and `.dirty` at the end if there are
  changes that are not committed. The server has the same rule.

It needs Python 3.9 and e2fsprogs (`brew install e2fsprogs` on a Mac), no root
rights, and mounts nothing. The same inputs give the same image, byte for byte,
with the same version of e2fsprogs.

## Using an image

Flash once, use once. No file on the card has to be made, changed or read.

1. Write the image to the card, see "Writing the card".
2. Put the card in the device. Connect Ethernet and switch on. Do not hold the
   button on the board while the power comes on.
3. Wait about three minutes. A PCIe card restarts once by itself.
4. Open **https://gluur.local** on a computer in the same network. The browser
   warns, because the device made its certificate itself.
5. Choose the name and password of the administrator.

**Do step 5 at once, on a network that you trust: the first person who opens the
page becomes the administrator.** If others can reach the device before you, use
`[admin]`, see "Settings on the card".

If you have more than one device, the next ones are `gluur-2.local`,
`gluur-3.local` and so on. If no such name works, look in the list of devices of
your router for `gluur-` with four digits or letters, and open `https://` with that address.

If the page wants a login that you never made, you see another device, or somebody else was
faster. In the second case write the image again.

With the Go server the page is at `http://`, and its login is `admin` with password
`admin` until you set another one. Do that at once.

## Inputs

| File | Contents |
|---|---|
| `fip.bin` | first boot loader and U-Boot, from [`boot-sg2002`](https://github.com/gluur/boot-sg2002) |
| `boot.sd` | kernel, device tree and ramdisk, from the releases of [`linux-sg2002`](https://github.com/gluur/linux-sg2002/releases) |
| `modules/RELEASE/` | modules of that kernel, as in `/lib/modules`, from the same release |
| `gluur-alpine-*.tar.gz` | the system, from the `alpine` repository; exactly one |
| `server/NanoKVM-Server`, `server/web/` | the Go server and its web page, or: |
| `server/gluur` | the Rust server, in place of those two |
| `coda980.bin` | optional: other firmware for the video encoder than that in `firmware/` |
| `fw_vcodec/` | optional: more files for `/usr/share/fw_vcodec`; the same name wins over `firmware/` |
| `nk_srtp.ko` | optional, if it is not in `modules/` |
| `firmware/` | optional: more files for `/lib/firmware`; the same name wins over `firmware/` of this repository |
| `usb-id` | optional, for the Rust server: vendor and product number of its USB device, such as `1234:abcd` |
| `private-image` | optional, any text: this image is never released. Only then may `usb-id` be a number for tests |
| `authorized_keys` | optional: public SSH keys that may log in as root |
| `flags` | optional: names of flag files for partition 1, separated by spaces |

Normally there is no `flags`. Known flags: `no-hw-pins`, `no-wifi`, `usb.disk0`,
`usb.rndis0`, `usb.ncm`, `disable_hid`, `usb.notwakeup`, `BIOS`.

- **Wi-Fi** is on, with drivers and firmware for the chips AIC8800 and RTL8733BS. No real
  Wi-Fi chip was tried yet. If the start hangs, make an empty file `no-wifi` on
  partition 1, or build with that flag: then no Wi-Fi driver is loaded.
- `no-hw-pins` is for tests only: no power and reset buttons on the web page, and
  perhaps no picture. The start does not press these buttons without it either;
  `HARDWARE.md` in the `alpine` repository has the reasons.

The builder refuses an image that cannot start: a different kernel release in
`boot.sd`, `modules/` and `nk_srtp.ko`, a `boot.sd` over 16 MB or with a wrong
checksum, a kernel too large for its place in memory, a ramdisk that mounts
another partition. It also refuses private keys and accounts with a password.
`--test` accepts a stand-in for `fip.bin` and marks the image as a test.

**The USB number `1209:0001` may never be in a released image.** pid.codes keeps it
for private tests. The builder refuses it, and the others up to `1209:0010`, without
the file `private-image`. A release needs a number of its own, or none.

**With `authorized_keys` in the inputs, every device made from the image lets
those keys in.** The builder prints them. Do not publish such an image.

## Layout

| Partition | Start | Size | Contents |
|---|---|---|---|
| 1, FAT16, active | sector 1 | 32 MB | `fip.bin`, `boot.sd`, `ver`, `manifest.txt`, flags |
| 3, FAT16 `GLUUR` | 32 MB | 16 MB | settings from the owner, see "Settings on the card" |
| 2, ext4 | 48 MB | 2032 MB | the system; the file system in the image has 256 MB |
| 4, ext4 `GLUUR-DATA` | 2080 MB | the rest of the card | `/data`: images for the virtual drive. Not in the image, the first start makes it |

Partition 3 lies before partition 2, so that the image stays small. The number of
partition 2 has to stay, because the ramdisk looks for it.

The system uses 70 MB now, and 16 MB more for its journal. The 2 GB leave room for
years of packages, for the server's versions and for its settings. It never
grows beyond that, so images cannot fill the system.

| Card | `/data` |
|---|---|
| 4 GB | about 2 GB |
| 8 GB | about 6 GB |
| 64 GB | about 62 GB |
| less than 2336 MB | none; the system works |

Use 4 GB or more; for installation images rather 16 GB.

Partition 1 has the stock card's values except for the size: there is room for a
second `boot.sd` and the start logs. `fip.bin` comes first and in one piece. The
stock partition has 16 MB; that the boot ROM accepts 32 MB is **not tested**.

U-Boot passes `root=/dev/mmcblk0p2`, but the ramdisk does not read it: it mounts
`/dev/mmcblk0p2` by name, after `e2fsck` if the first try fails. It grows
nothing. The service `gluur-fs` grows the file system to the size of partition 2
at the first start, and `gluur-data` makes partition 4. Both go on after a power
cut. The `alpine` repository describes them.

## Writing the card

**This erases the system, its settings and the files on the settings partition.** Keep the old card, or a copy of it,
to go back. The data partition of an earlier image comes back
with its files at the first start. This is also true for a card with the older
layout, which had the data on partition 3 and no settings partition: the data
starts at the same place, 2080 MB. If only the system on such a card is
replaced and not the partition table, `/data` stays off, nothing is changed, and
the start log says so. To give a card away, erase all of it. Data of
other systems, such as the stock one, is overwritten.

On a Mac (on Linux: `lsblk`, `/dev/sdX`, `bs=4M conv=fsync`):

    shasum -a 256 -c gluur-sg2002-0.1.0.img.sha256
    diskutil list external                    # find the card by its size
    diskutil unmountDisk /dev/diskN
    sudo dd if=gluur-sg2002-0.1.0.img of=/dev/rdiskN bs=4m
    sync
    diskutil eject /dev/diskN

That is all. Put the card in the device.

## Settings on the card (optional, for advanced users)

Whoever wants to can give the device settings before its first start. After
writing the card, put it in the computer again, so that the volume `GLUUR`
appears. It holds `README.txt` and `gluur.toml.example`, which explain every setting:
first administrator, SSH, hostname, network, certificate. Copy the example
to `gluur.toml`, fill in what you need, and add `authorized_keys`, `tls.crt` and
`tls.key` if you want. The device imports them at the next start, removes them
and writes `result.txt`, which nobody has to read. With a `hostname` the address is
`https://HOSTNAME.local` in place of `gluur.local`. The texts come from `card/`; the
example is that of the server's repository.

If there is a mistake in the files, nothing is imported, and `result.txt` names the
file and the line. As long as there is no administrator, a mistake in `gluur.toml`,
or a wrong name such as `gluur.toml.txt`, also closes the page: **nobody can make the
first administrator until the file is corrected or removed** and the device has
started again. The same happens if the partition `GLUUR` is damaged and cannot be
mounted; then write the image again.

Only the Rust server can import them. **In an image with the Go server** the files
stay as they are, and `result.txt` says so. There SSH can only be switched on by a
key in the image, by `authorized_keys` on `boot`, or on the web page:

    cp ~/.ssh/id_ed25519.pub /Volumes/boot/authorized_keys

SSH accepts keys only. It is off without a key on `boot`, unless it was switched
on.

## The Rust server

With `server/gluur` in the inputs, the image starts that server. It defines the USB
device and manages the network; the `alpine` repository describes what is around
it. What differs for the owner:

- It listens on IPv4 only. `gluur_listen` in `/etc/conf.d/gluur` changes that; read
  the warning there.
- Without a USB number (`usb-id`, or `gluur_usb_id` in `/etc/conf.d/gluur`) there is no keyboard, mouse and drive.
- It connects Wi-Fi, from `[wifi]` in the settings or on the web page.
- The display stays dark.
- If the server does not start, Ethernet comes up with DHCP after about a minute.

## If it does not come up

Only for finding a fault: put the card in a computer and read
`log/start-NNNN.txt` on `boot`. If there is a file named `rec` there, remove it:
with it, or with the button held, the ramdisk shares the whole card over USB and
does not start the system. No file there means that the start stopped
before the system ran: `fip.bin`, `boot.sd` or the root file system. A kernel
crash is not in the log.

## Tests

    tests/inspect.sh IMAGE                    # what is in it, with other tools
    tests/refuse.sh INPUTS                    # wrong inputs
    tests/start.py IMAGE KERNEL WORK          # one start with a simulated Wi-Fi radio, a few minutes
    tests/qemu.py IMAGE KEY KERNEL WORK       # starts it, see the file
    tests/picokvm.sh INPUTS                   # all of this for the PicoKVM

`inspect.sh` needs `mtools` and `fsck.fat`. The start in QEMU uses cards of 2,
4, 8 and 64 GB, cuts the power at chosen sectors, takes about two hours and
2 GB of room. It uses the image's
root file system and the ramdisk's own `init`, but a generic kernel, and an SD
card at the same device name. It proves nothing about the boot ROM, U-Boot, our
kernel and its modules, the GPIO pins, video, the display, USB or Wi-Fi. The
settings are imported by `tests/standin-gluur`, a small script that is only for
tests, or by the real program if `PROGRAM` names one. An image with the Rust
server is tested with that server, but its video part finds no hardware there.

## Licence

GPL-3.0, see `LICENSE`. The files in `firmware/` are not covered by it; see
[`firmware/README.md`](firmware/README.md).
