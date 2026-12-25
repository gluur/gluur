# Gluur SD card image

Puts the boot loader, kernel, Alpine system, server and firmware together into
one image for the SD card of a KVM board with the SG2002 chip.

    ./build-image.sh INPUTS out/gluur.img

This writes `gluur.img`, `gluur.img.sha256` and `gluur.img.manifest.txt`. It
needs Python 3.9 and e2fsprogs (`brew install e2fsprogs` on a Mac), no root
rights, and mounts nothing. The same inputs give the same image, byte for byte,
with the same version of e2fsprogs.

## Inputs

| File | Contents |
|---|---|
| `fip.bin` | first boot loader and U-Boot |
| `boot.sd` | kernel, device tree and ramdisk |
| `modules/RELEASE/` | modules of that kernel, as in `/lib/modules` |
| `gluur-alpine-*.tar.gz` | the system, from the `alpine` repository; exactly one |
| `server/NanoKVM-Server`, `server/web/` | the server and its web page |
| `coda980.bin` | firmware of the video encoder |
| `fw_vcodec/` | optional: more files for `/usr/share/fw_vcodec`, such as `monet.bin` |
| `nk_srtp.ko` | optional, if it is not in `modules/` |
| `firmware/` | optional: files for `/lib/firmware` (Wi-Fi) |
| `authorized_keys` | optional: public SSH keys that may log in as root |
| `flags` | optional: names of flag files for partition 1, separated by spaces |

Known flags: `no-hw-pins`, `wifi`, `usb.disk0`, `usb.disk0.ro`, `usb.rndis0`,
`usb.ncm`, `disable_hid`, `usb.notwakeup`, `BIOS`. Without `wifi` the image has
a file `no-wifi` on partition 1, and no Wi-Fi driver is loaded.

The builder refuses an image that cannot start: a different kernel release in
`boot.sd`, `modules/` and `nk_srtp.ko`, a `boot.sd` over 16 MB or with a wrong
checksum, a kernel too large for its place in memory, a ramdisk that mounts
another partition. It also refuses private keys and accounts with a password.
`--test` accepts a stand-in for `fip.bin` and marks the image as a test.

**With `authorized_keys` in the inputs, every device made from the image lets
those keys in.** The builder prints them. Do not publish such an image.

## Layout

| Partition | Start | Size | Contents |
|---|---|---|---|
| 1, FAT16, active | sector 1 | 32 MB | `fip.bin`, `boot.sd`, `ver`, `manifest.txt`, flags |
| 2, ext4 | 32 MB | 256 MB | the system |

Partition 1 has the stock card's values except for the size: there is room for a
second `boot.sd` and the start logs. `fip.bin` comes first and in one piece. The
stock partition has 16 MB; that the boot ROM accepts 32 MB is **not tested**.

U-Boot passes `root=/dev/mmcblk0p2`, but the ramdisk does not read it: it mounts
`/dev/mmcblk0p2` by name, after `e2fsck` if the first try fails. It grows
nothing. The service `gluur-fs` grows partition 2 at the first start, to 8 GB
or the end of a smaller card, and only if there is no partition 3.

## Writing the card

**This erases the card**, also a partition 3 with data: the image has a new
partition table. Keep the old card, or a copy of it, to go back.

On a Mac (on Linux: `lsblk`, `/dev/sdX`, `bs=4M conv=fsync`):

    shasum -a 256 -c gluur.img.sha256
    diskutil list external                    # find the card by its size
    diskutil unmountDisk /dev/diskN
    sudo dd if=gluur.img of=/dev/rdiskN bs=4m
    sync

Take the card out and put it in again. The volume `boot` appears. Then:

    cp ~/.ssh/id_ed25519.pub /Volumes/boot/authorized_keys    # if not in the image
    touch /Volumes/boot/no-hw-pins                            # if not in the image
    diskutil eject /dev/diskN

## First start

1. Connect Ethernet with DHCP. Do not hold the button on the board while the
   power comes on, and do not make a file named `rec`: with either, the ramdisk
   shares the whole card over USB and does not start the system.
2. Switch on and wait three minutes. A PCIe card restarts once by itself, when
   it has found out what board it is.
3. The display shows the address. Without a display, look in the DHCP server.
4. `ssh root@ADDRESS`. Compare the host key with the one in `/etc/ssh` if you
   can; it is made at the first start and differs for each device.
5. **Set a login on the web page at once.** Until then the server accepts its
   built-in one, `admin` with password `admin`. Keep the device on a trusted
   network until that is done. It also sets root's password.
6. When all is well, delete `/boot/no-hw-pins` and restart.

With `no-hw-pins` the power and reset buttons on the web page do nothing, the
disk light of an alpha board is not read, and the reset of the HDMI receiver is
not driven, so there may be no picture. That is no fault of the image.

If it does not come up: put the card in a computer and read
`log/start-NNNN.txt` on `boot`. No file there means that the start stopped
before the system ran: `fip.bin`, `boot.sd` or the root file system. A kernel
crash is not in the log.

## Tests

    tests/inspect.sh IMAGE                    # what is in it, with other tools
    tests/refuse.sh INPUTS                    # wrong inputs
    tests/qemu.py IMAGE KEY KERNEL WORK       # starts it, see the file

`inspect.sh` needs `mtools` and `fsck.fat`. The start in QEMU uses the image's
root file system and the ramdisk's own `init`, but a generic kernel, and an SD
card at the same device name. It proves nothing about the boot ROM, U-Boot, our
kernel and its modules, the GPIO pins, video, the display, USB or Wi-Fi.

License: GPL-3.0, see `LICENSE`.
