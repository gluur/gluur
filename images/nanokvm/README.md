# Image for the NanoKVM Cube and PCIe

A complete system for these boards, which have the chip SG2002: boot loader, kernel, Alpine Linux, the Gluur server and all firmware.

> [!WARNING]
> This is a test version. Keep the original card as the way back.

    ./build-image.sh INPUTS nanokvm

This writes `out/gluur-nanokvm-VERSION.img`, with `.sha256` and `.manifest.txt`, and the two parts of an
update, see [Updates of the system](#updates-of-the-system). The definition is in [`image.py`](image.py).

The NanoKVM Lite has [an image of its own](../nanokvm-lite/README.md), made from this one.

## Features

- The web page, over HTTPS with a certificate that the device makes itself
- The first visitor chooses name and password of the administrator; nobody after that can
- The name `gluur.local` in the local network
- The display shows the name that is announced now, such as `gluur-2.local`
- The name of the device can be chosen in the web page, and counts at once
- The device can be made as new, with one empty file on the card
- SSH is off in a new device
- SSH for root, once you switch it on in the web page: with the password of the first administrator, or with a key
- The volume `GLUUR` for settings, which nobody has to use
- `/data` on the rest of the card, for the images of the virtual drive
- Each part of the server has a locked account of its own
- Drivers for the HDMI input and the video encoder
- Our own firmware for the H.264 encoder
- Firmware for the H.265 encoder
- Encryption of the video in hardware
- The small display, with address and state
- Wi-Fi with the chip AIC8800D80
- Wi-Fi with the chip AIC8800DC
- Wi-Fi with the chip AIC8800D80X2
- Wi-Fi with the chip RTL8733BS
- Firmware for Bluetooth on these four chips; Gluur does not use it yet
- Our server only, and nothing of the server of the stock system
- Room for two complete systems, so that an update can go back; the first one is in the image
- The system is read-only; settings, keys and logs have a partition of their own
- A new system whose server does not start is given up, and a system that hangs restarts
- The clock is set over the network, from time servers of your choice
- The part of the server that looks for updates reaches only DNS and HTTPS
- The messages of the start on the serial port UART1, and then a login for root with its password
- The manifest on the card names the version of each part
- The small display works from the boot loader on, also at the first start; the device finds out by itself which one it has

This is the list in [`features`](features). A test looks for each of them in a finished image. Wi-Fi and the
power button were not tried on a device yet.

## What is ours, and what is closed

| Part | Origin |
|---|---|
| Server, with the library that controls capture and encoding | **Ours** |
| H.264 encoder firmware, `coda980.bin` | **Ours**, in place of the original |
| Driver for encrypted video, `nk_srtp` | **Ours** |
| Kernel, other drivers, Alpine | Open source, with our fixes |
| Boot loader, `fip.bin` | Open source by Sophgo and others, with our fixes, and built by us in [`soc/sg200x/boot`](../../soc/sg200x/boot/README.md) |
| H.265 encoder firmware, Wi-Fi and Bluetooth firmware | Closed, from the makers |

## Using an image

You write the card once. No file on it has to be made, changed or read.

1. [Write the image to the card](#writing-the-card).
2. Put the card in the device while it has no power. Connect Ethernet, HDMI and USB.
   Do not hold the button on the board while the power comes on.
3. Wait about three minutes. A PCIe card restarts once by itself.
4. Open **https://gluur.local** on a computer in the same network. The browser
   warns, because the device made its certificate itself.
5. Choose the name and password of the administrator.

**Do step 5 at once, on a network that you trust: the first person who opens the
page becomes the administrator.** If others can reach the device before you, use
`[admin]`, see [Settings on the card](#settings-on-the-card-optional-for-advanced-users).

If you have more than one device, the next ones are `gluur-2.local`,
`gluur-3.local` and so on. If no such name works, look in the list of devices of
your router for `gluur-` with four digits or letters, and open `https://` with that address.

If the page wants a login that you never made, you see another device, or somebody else was
faster. In the second case write the image again.

## Inputs

[`parts.lock`](parts.lock) lists the parts: version, commit, checksum and origin. The builder takes no others.

    tools/parts.py fetch nanokvm INPUTS        # gets the public parts, and says what is missing
    tools/kernel.py nanokvm INPUTS             # builds the kernel on x86-64 Linux, or takes a finished one: add its folder "pkg"
    tools/parts.py show nanokvm                # listed and newest versions
    tools/parts.py update nanokvm INPUTS alpine=v0.1.0     # after a new version of a part: writes the new checksums
    tools/kernel.py --list nanokvm INPUTS PACKAGE          # after a change of the kernel: this one from now on
    ./build-image.sh --unlocked INPUTS nanokvm # takes other files; the image is marked and is no release

The kernel comes from the commit in `parts.lock`, and every build of that commit gives the same files. So an image has exactly the kernel that was
tested, whoever builds it.

| File | Contents |
|---|---|
| `boot.sd` | kernel, device tree and ramdisk, built from [`soc/sg200x`](../../soc/sg200x/README.md) of this repository |
| `modules/RELEASE/` | modules of that kernel, as in `/lib/modules`, from the same build |
| `gluur-alpine-*.tar.gz` | the system, from the `gluur/alpine` repository; exactly one |
| `server/gluur` | the server, from the `gluur/server` repository, for riscv64 |
| `licences/` | the licence texts of what is inside the server, by `tools/licences.py` of `gluur/server`, and those of the kernel, by `tools/kernel.py`; they go to `/usr/share/licenses/gluur` |
| `fip.bin` | optional: another boot loader than that in `firmware/` |
| `coda980.bin` | optional: other firmware for the video encoder than that in `firmware/` |
| `fw_vcodec/` | optional: more files for `/usr/share/fw_vcodec`; the same name wins over `firmware/` |
| `nk_srtp.ko` | optional, if it is not in `modules/` |
| `firmware/` | optional: more files for `/lib/firmware`; the same name wins over `firmware/` of this repository |
| `usb-id` | optional: vendor and product number of the USB device, such as `1234:abcd`. With `none` there is no USB device. Without the file it is the number of the server, `1d6b:0104` |
| `private-image` | optional, any text: this image is never released. Only then may `usb-id` be a number for tests |
| `authorized_keys` | optional: public SSH keys that may log in as root |
| `flags` | optional: names of flag files for partition 1, separated by spaces |

Normally there is no `flags`. Known flags: `no-hw-pins` and `no-wifi`.

- **Wi-Fi** is on, with drivers and firmware for the chips AIC8800 and RTL8733BS. Wi-Fi was
  not tried on a device yet. If the start hangs, make an empty file `no-wifi` on
  partition 1, or build with that flag: then no Wi-Fi driver is loaded.
- `no-hw-pins` is for tests only: no power and reset buttons on the web page, and
  perhaps no picture. The start does not press these buttons without it either;
  `HARDWARE.md` in the `gluur/alpine` repository has the reasons.

The builder refuses an image that cannot start: a different kernel release in
`boot.sd`, `modules/` and `nk_srtp.ko`, a `boot.sd` over 16 MB or with a wrong
checksum, a kernel too large for its place in memory, a ramdisk with an `/init`, which
would mount always the same system, or an Alpine archive that is made for another server or for a system that is not read-only. It also
refuses private keys and accounts with a password.

The builder refuses a `usb-id` that is reserved for private tests, unless the file `private-image` is there.

**With `authorized_keys` in the inputs, every device made from the image lets
those keys in.** The builder prints them. Do not publish such an image.

## Layout

| Partition | Start | Size | Contents |
|---|---|---|---|
| 1, FAT16, active | sector 1 | 32 MB | `fip.bin`, `uEnv.txt`, `ver`, `manifest.txt`, flags |
| 3, FAT16 `GLUUR` | 32 MB | 16 MB | settings from the owner, see [Settings on the card](#settings-on-the-card-optional-for-advanced-users) |
| none | 48 MB | 1 MB | the mark: which system starts, in the sectors 0x18000 and 0x18400 |
| 2, squashfs | 49 MB | 256 MB | system a |
| 4, extended | 305 MB | 1313 MB | the partitions from 5 to 8; its first MB has their tables |
| 5 | 306 MB | 16 MB | kernel a: `boot.sd` |
| 6 | 322 MB | 16 MB | kernel b |
| 7 | 338 MB | 256 MB | system b |
| 8, ext4 `GLUUR-STATE` | 594 MB | 1024 MB | settings, users, SSH keys, installed servers, logs |
| 9, ext4 `GLUUR-DATA` | 1618 MB | the rest of the card | `/data`: images for the virtual drive |

MB is 1048576 bytes here. The image has kernel and system a. The first start makes partitions 8 and 9; an update writes kernel and system b.
The server and the `gluur/alpine` repository have the same places in their code, so nobody may change them.

Partition 9 begins behind the end of the extended partition, so that the first start does not have to change the first sector of the card.
Linux reads that without a problem. Programs such as GParted may complain about it.

Windows and macOS show partitions 1 and 3 and cannot read the others.

The system has about 45 MB of files and takes 17 MB on the card, with XZ and blocks of 128 KB. With LZ4 it would take 23 MB. In QEMU both
start in the same time, about 15 seconds.

| Card | `/data` |
|---|---|
| 4 GB | about 2 GB |
| 8 GB | about 6 GB |
| 64 GB | about 62 GB |
| less than about 1.9 GB | none; the system works |
| less than 1.7 GB | nothing is stored, and nobody can log in: too small |

Use 4 GB or more; for installation images rather 16 GB.

`fip.bin` comes first and in one piece.

## Which system starts

U-Boot reads `uEnv.txt` from partition 1; the file has a zero byte at its end. Its commands read the mark, choose the kernel, and give
Linux the partition of the system: `root=/dev/mmcblk0p2` or `p7`, with `gluur.system=a` or `b` and `gluur.start=kept`, `trial` or `other`.
[`mark.py`](mark.py) explains the mark, and the texts in [`card/uEnv.txt`](card/uEnv.txt) the rest.

- Normally the kept system starts. If its kernel cannot be loaded or has a wrong checksum, the other one starts.
- After an update the mark says that the other system starts once. U-Boot takes that out of the mark, and checks that, before it starts it.
  So whatever happens then, the next start uses the kept one.
- The server keeps a new system as soon as it has started without a fault; nobody has to log in. If it is not ready in time, it restarts the
  device, and if the server does not run, the guard of the `gluur/alpine` repository does it after 15 minutes. After a crash of the kernel it restarts after 10 seconds.

Nothing on the device ever writes `fip.bin`, `uEnv.txt` or the first sector.

Linux 7 starts the watchdog of the chip with its first instructions, and feeds it for 180 seconds. From then on the guard does that, every 5
seconds. So a kernel that hangs, or a system that never gets as far as the guard, restarts the device after at most four and a half minutes; on
trial, the kept system starts then. The guard also restarts the device in order, once, if the server of the kept system runs but has not answered for
ten minutes. It does nothing if somebody stopped the server.

### The small display

U-Boot shows what it does on the small display. The line `gluur_screen=` in `uEnv.txt` says which one: `auto` looks for it, `cube` or `pcie` takes that one,
and `none`, in the image for the Lite, uses none. The search is that of the system, in the same order, see
[the page of the boot loader](../../soc/sg200x/boot/README.md#display-button-and-usb-drive). Without a display that answers, it stays dark until Linux runs.
Linux gets `gluur.screen=NAME` if there is a picture.

### The SD card as a USB drive

U-Boot can give the whole card to the computer on the USB port. It erases nothing, and starts only in three ways:

- The file `usb-drive` on partition 1. U-Boot removes it first, and looks whether it is gone, so it counts once.
- `gluur_once=usb` in the mark. It is also taken out first. The button in the web page (**Settings**, **Device**) does this.
- The button, held for 3 seconds from the start. Only with a known display, because only then it is known that there is a button.

If the file or the mark cannot be changed, the system starts normally. The drive ends with an eject on the computer, or after 5 minutes in
which the computer neither reads nor writes. Then the device restarts.

The line `gluur_idle=` in `uEnv.txt` changes that time: `1`, `5`, `15` or `60` minutes, or `0` for never. Any other value means 5 minutes.
`gluur_page_idle=` in the mark, with the same values, counts before it. U-Boot keeps that line when it writes the mark. The web page
writes it (**Settings**, **Device**), and that is the easy way to change the time. To change `uEnv.txt`, use these commands on the device and not a
text editor: the file ends with a zero byte that U-Boot needs.

    mount -o remount,rw /boot
    sed -i 's/^gluur_idle=.*/gluur_idle=15/' /boot/uEnv.txt
    sync
    mount -o remount,ro /boot

> [!WARNING]
> The computer can read and write the whole card. Windows or macOS may offer to format or initialize the parts that they cannot read. **Always say no**: it erases the system or
> your settings.

### Cards that were written before 0.1.0-rc.6

An update changes neither `fip.bin` nor `uEnv.txt`. With an older card, the display stays dark until Linux runs, and there is no USB drive, also after an update to this version.
For both, write the image to the card again. That erases the card.

## Updates of the system

The build also writes the two parts of an update, from the same files as the image:

| File in `out/` | Contents |
|---|---|
| `gluur-nanokvm-VERSION.kernel` | `boot.sd` |
| `gluur-nanokvm-VERSION.system` | the read-only system, with modules, firmware and server |

The tool `gluur-sign` of the `gluur/server` repository makes the signed file of them. VERSION is also in `/etc/gluur-system-version`, and
the server compares both, so take exactly this version. SERVER is the version of the server that is inside, see `parts.lock` without the `v`:

    gluur-sign prepare --system VERSION SERVER nanokvm-cube,nanokvm-pcie update.tosign out/gluur-nanokvm-VERSION.kernel out/gluur-nanokvm-VERSION.system

The file names its boards, and a device takes no other one. Never add `nanokvm-lite` here: it has [an image of its own](../nanokvm-lite/README.md).

An update never has `fip.bin`, `uEnv.txt` or files of partition 1 in it. If those have to change, the card must be written again.

### By hand, over SSH

For a device whose own system cannot install one. SSH must be on, for root:

    tools/install-over-ssh.sh --restart out/gluur-nanokvm-VERSION root@ADDRESS

It checks the board and the places on the card, writes the system that does not run, compares the checksums read from the card, and starts the
new system once. The new system stays if its server starts. The device must have an administrator for that. The file has no signature here, so take one
that you built, or compare its checksum.

If the new system or its server does not start, the device starts the old one again: by itself after a crash, or after 15 minutes at
most. If it does not, pull the plug once. The old system is not changed. Settings are on another partition and count for both.

## Writing the card

**This erases the system, its settings and the files on the settings partition.** Keep the old card, or a copy of it,
to go back. Images in `/data` from an earlier card of this layout come back
at the first start. To give a card away, erase all of it. Data of
other systems, such as the stock one, is overwritten.

First [check the image](../../BUILDING.md#checking-a-release): the signature, and then the checksum. On a Mac (on Linux: `lsblk`, `/dev/sdX`,
`bs=4M conv=fsync`):

    diskutil list external                    # find the card by its size
    diskutil unmountDisk /dev/diskN
    sudo dd if=gluur-nanokvm-VERSION.img of=/dev/rdiskN bs=4m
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
`https://HOSTNAME.local` in place of `gluur.local`. The texts come from `card/`.

If there is a mistake in the files, nothing is imported, and `result.txt` names the
file and the line. As long as there is no administrator, a mistake in `gluur.toml`,
or a wrong name such as `gluur.toml.txt`, also closes the page: **nobody can make the
first administrator until the file is corrected or removed** and the device has
started again. The same happens if the partition `GLUUR` is damaged and cannot be
mounted; then write the image again.

## Factory reset

Make an empty file with the name `factory-reset` on the volume `GLUUR` or on the first partition of the card, and start the device. The device removes the
file, and then erases all settings, users, passwords, keys and certificates, and the installed updates of the server. The
system and the images in `/data` stay. After that the device is as new:
**the first person who opens the page becomes the administrator.** To be sure that this is you, put a `gluur.toml` with
`[admin]` next to the file: it is read right after the reset, before the network.

If only the password is lost, do not make this file. `gluur.toml` with `[admin]` alone gives you a new password and keeps everything else.

Files are deleted, not overwritten. To give the card away, erase all of it.

An administrator can do the same in the web page (**Settings**, **Device**), and there the images in `/data` can go too.

## SSH

SSH is off in a new device. Switch it on in the web page, or with `[ssh]` in
`gluur.toml`. Log in as `root`:

    ssh root@gluur.local

- The password is the one of the first administrator. When you change it in the web
  page, it changes here too. If that user is removed or disabled, root has no password.
- A key works too, with or without a password. Add and remove keys in the web page,
  or bring one with `authorized_keys`. Keys in other files do not count.
- **SSH does not ask for the login code**, so the password alone gives access to the
  whole device. Take a long one.
- After a few wrong passwords an address has to wait before it can try again.
- Switching SSH off or changing the password ends open SSH sessions. Removing a key does not.

As long as nobody has used the switch, a key also switches SSH on: one in `authorized_keys` on the partition `boot`, from the inputs or
from you, or on the volume `GLUUR`. Off stays off, with keys too.

## Serial port

The start writes its messages to UART1 of the board, with the version of Gluur in the first line of the system. Then the system asks for a login there. On a NanoKVM Cube the port is at the pins `U1`. It
needs an adapter from USB to serial with **3.3 V**:

| Adapter | Board |
|---|---|
| RXD | `TX` of U1 |
| TXD | `RX` of U1 |
| GND | `G` or `GND` |

Leave the supply pin of the adapter free. The speed is 115200 baud, for example `screen /dev/ttyUSB0 115200`, or `/dev/tty.usbserial-…` on a Mac.

- Log in as `root`, with the password of the first administrator. Before there is one, nobody gets in. This does not depend on the switch for SSH.
- When the password changes, an open login ends. After a wrong one the port waits 3 seconds, and there is no lock.
- Linux itself writes warnings and its main messages there. For all of them put `loglevel=8` in place of `loglevel=6` in `uEnv.txt` on partition 1.
- A card that was written with 0.1.0-rc.5 or older and got the updates has the login on UART1 too, but writes its messages to UART0.

## The server

The server shows the web page, defines the USB device and manages the network; the
`gluur/alpine` repository describes what is around it. What the owner should know:

- The boards have no clock with a battery. After a power cut the clock goes on from the last time that was stored, which happens once an hour,
  and never from before the date of the installed version. So without a network it is behind by up to an hour, plus the time without power.
  If no time server has answered since the start, it takes the time of the browser when an administrator logs in.
- It listens on IPv4 only. `gluur_listen` in `/var/lib/gluur/gluur.conf` changes that; read
  the warning in `/etc/conf.d/gluur`.
- The USB number is built in (`usb-id`); `gluur_usb_id` in `/var/lib/gluur/gluur.conf` wins over it. An update brings the number of the new version, and the computer then sees a new device.
- USB starts slow, so that a BIOS can use the keyboard, and gets fast when the operating system asks for it. The web page can fix the speed
  (**Settings**, **Device**).
- The name of the device is `gluur.local`, or the one from the web page or from `gluur.toml`. A new name counts at once. The router gets it when the device connects
  the next time, at the latest after a restart.
- It connects Wi-Fi, from `[wifi]` in the settings or on the web page.
- The small display shows the address and the state. The button of the device wakes it
  and shows the next page. On the board version that the system calls
  `alpha`, see `/etc/kvm/hw`, it is on I²C bus 1, where the server does not look, so it stays dark.
- If the server does not start, Ethernet comes up with DHCP after about a minute.

## If it does not come up

Only for finding a fault: put the card in a computer with Linux and read the start logs on partition 8. Windows and macOS cannot read them.

    sudo debugfs -R 'ls -p /log' /dev/sdX8
    sudo debugfs -R 'cat /log/start-0001.txt' /dev/sdX8

No partition 8 there means that the start stopped
before the system ran: `fip.bin`, the kernel or the system. The serial port shows how far it came, see above. A kernel crash is not in the log. If
the device kept its power, the start after it has the last messages of the kernel: over SSH, `mount -t pstore pstore /sys/fs/pstore` and look there.

## Tests

The general tests are in the page about [building](../../BUILDING.md#tests). Only for this image, from the top folder of the repository:

    images/nanokvm/tests/inspect.sh IMAGE               # what is in it, with other tools
    images/nanokvm/tests/no_usb.py IMAGE [UBOOT KERNEL WORK]   # only for an image without `usb-id`: nothing in it makes a USB device
    images/nanokvm/tests/features.py IMAGE [KERNEL WORK]    # everything in the list of features? With KERNEL it is also started once
    images/nanokvm/tests/start.py IMAGE KERNEL WORK     # one start with a simulated Wi-Fi radio, a few minutes
    images/nanokvm/tests/qemu.py IMAGE KEY KERNEL WORK  # many starts, about two hours
    images/nanokvm/tests/uboot.py UBOOT KERNEL BOOT.SD WORK     # the commands in uEnv.txt, with every state of the mark; uboot.sh makes UBOOT
    images/nanokvm/tests/trial.py UBOOT KERNEL IMAGE KEY WORK   # a whole card from U-Boot on: trial, guard, watchdog, and back
    images/nanokvm/tests/hang.py UBOOT KERNEL IMAGE KEY WORK    # systems, guards and servers that hang, with a watchdog that counts
    images/nanokvm/tests/update.py UBOOT KERNEL IMAGE KEY PROGRAMS WORK   # updates over the web page, also with power cuts
    images/nanokvm/tests/by_hand.py UBOOT KERNEL OLD.IMG NEW WORK     # tools/install-over-ssh.sh
    images/nanokvm/tests/from_release.py UBOOT KERNEL IMAGE PROGRAMS OLD OLDPROGRAM WORK   # the update from an older version, and back
    images/nanokvm/tests/clock.py UBOOT KERNEL IMAGE KEY WORK   # time servers, from the page and the card, with an answer and without
    images/nanokvm/tests/hostname.py UBOOT KERNEL IMAGE KEY WORK   # the name of the device, from the page and the card, also when another device has it
    images/nanokvm/tests/reset.py UBOOT KERNEL IMAGE KEY WORK   # the factory reset, from the server and from the file on the card, also with power cuts
    images/nanokvm/tests/random_wait.py UBOOT KERNEL IMAGE KEY WORK   # a new card waits for random numbers before it makes keys
    images/nanokvm/tests/eject.py UBOOT KERNEL IMAGE KEY WORK   # a Linux computer locks the CD, and it comes out by force
    images/nanokvm/tests/ssh.py UBOOT KERNEL IMAGE PROGRAMS WORK [OLD OLDPROGRAM]   # SSH switched on in the web page, its password, and an update from OLD and back
    images/nanokvm/tests/console.py UBOOT KERNEL IMAGE WORK     # the messages of the start and the login on UART1
    images/nanokvm/tests/keys.py UBOOT KERNEL IMAGE PROGRAMS WORK [OLD OLDPROGRAM]  # keys for SSH added and removed in the web page, a damaged list, one in /boot, and an update from OLD and back

KERNEL is made by `images/nanokvm/tests/kernel.sh`, from the source and the options of the kernel for the board. Only the machine of QEMU is
added, with a watchdog that runs from the start of its driver on, as on the board. `kernel.py` compares the
two kernels, and most of the tests start with it: a kernel that can do more than the board would hide faults. For an update from an image with another
version of Linux, KERNEL is a folder with both, `5.10` and `7.3`. `qemu.py` takes the folder of a
kernel from Alpine or Debian, so it does not have that check.

`inspect.sh` needs `mtools` and `fsck.fat`. The start in QEMU uses cards of 1, 2,
4, 8 and 64 GB, cuts the power at chosen sectors, takes about two hours and
2 GB of room. It uses the image's
root file system, but a generic kernel, and an SD card at the same device name. The
drivers of that kernel come from a ramdisk of the test, which then mounts `root=` as
the kernel on the board does. With a kernel that has its drivers inside,
`start.py` and `features.py` use the ramdisk of the image as it is. It proves nothing about the boot ROM, U-Boot, our
kernel and its modules, the GPIO pins, video, the display, USB or Wi-Fi. The server
runs there, but it finds no video hardware and no display.
