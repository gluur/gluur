#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""The kernel for the tests in QEMU must not be able to do more than the one for the board: a test would then pass with a system call or a
file system that the device does not have.

    images/nanokvm/tests/kernel.py TEST BOARD     # fails if TEST has an option that BOARD has not, except those in MACHINE
    images/nanokvm/tests/kernel.py options        # what kernel.sh adds to the options of the board

TEST and BOARD are kernels (Image) with their configuration inside, configurations, or for BOARD the boot.sd or the image of a card.

Where a test starts systems with different versions of Linux, its KERNEL is a folder with a kernel for each, named like 5.10 and 7.3.
"""
import lzma
import os
import re
import sys
import zlib

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "lib")]
import common  # noqa: E402
import fit  # noqa: E402
import kernel_file  # noqa: E402

# The machine of QEMU: PCI, its SD card, network, disk, serial line, clock and restart, and a watchdog
ADD = """SOC_VIRT PCI PCI_HOST_GENERIC MMC_SDHCI_PCI VIRTIO_MENU VIRTIO_PCI VIRTIO_MMIO VIRTIO_NET VIRTIO_BLK SERIAL_OF_PLATFORM
    HVC_RISCV_SBI POWER_RESET POWER_RESET_SYSCON POWER_RESET_SYSCON_POWEROFF RTC_DRV_GOLDFISH WATCHDOG SOFT_WATCHDOG I6300ESB_WDT SQUASHFS_XZ""".split()
# Only with MORE in the environment, see kernel.sh
MORE = os.environ.get("MORE", "").split()
# The word "computer" there: the machine is also the computer at the USB port of the device. The board itself has no USB host.
COMPUTER = "computer" in MORE
if COMPUTER:
    MORE = "USB_DUMMY_HCD USB USB_STORAGE USB_HID SCSI BLK_DEV_SD BLK_DEV_SR CDROM".split()
# Not for QEMU: the vector instructions of the chip are of an old kind, it empties the cache of the page tables in a way of its own, and
# modules for the board must not load
LEAVE_OUT = "VECTOR NO_SFENCE_VMA MODULES DEBUG_INFO".split()
# What comes with ADD. A star stands for any letters. No system call, no file system, nothing that a program could ask for.
WITH_THEM = """PCI_* PCIE* PCIEASPM* BLK_MQ_PCI BLK_MQ_VIRTIO GENERIC_MSI_IRQ* VIRTIO VIRTIO_PCI_LEGACY NET_FAILOVER FAILOVER HVC_DRIVER
    NET_VENDOR_* SERIAL_8250_PCI SERIAL_8250_EXAR MMC_RICOH_MMC MMC_SDHCI_IO_ACCESSORS VGA_ARB* RISCV_SBI_V01 SIFIVE_PLIC
    MMC_CQHCI MMC_SDHCI_UHS2 EEPROM_93CX6 SERIAL_8250_MOXA_PCIE SERIAL_8250_PCILIB SERIAL_8250_PERICOM VIRTIO_ANCHOR VIRTIO_PCI_LIB*
    SG_POOL SND_PCI USB_PCI GOLDFISH POWER_SUPPLY DEVPORT REGMAP_MMIO MFD_SYSCON GENERIC_PHY INLINE_* CLINT_TIMER RISCV_TIMER""".split()
if COMPUTER:
    WITH_THEM += "BLK_DEV_BSG* SCSI_COMMON SCSI_DMA SCSI_LOWLEVEL SCSI_PROC_FS USB_AUTOSUSPEND_DELAY USB_DEFAULT_* USB_NET_DRIVERS".split()

# A test also starts the version before, whose kernel may not have these. They forbid something, or look at the page tables at the start.
STRICTER = "STRICT_KERNEL_RWX DEBUG_WX PTDUMP".split()


def configuration(path):
    with open(path, "rb") as f:
        head = f.read(4)
        data = b"" if os.path.getsize(path) > 64 << 20 else head + f.read()
    if not data:
        data = common.kernel(path)
    if data[:4] == b"\xd0\x0d\xfe\xed":
        data = fit.nodes(data)["/images/kernel-1"]["data"]
        if kernel_file.is_packed(data):
            data = kernel_file.unpack(data)
        elif data[:1] == b"\x5d":
            data = lzma.decompress(data)
        elif data[:2] == b"\x1f\x8b":
            data = zlib.decompress(data, 31)
    if b"IKCFG_ST" in data:
        data = zlib.decompressobj(31).decompress(data[data.index(b"IKCFG_ST") + 8:])
    return data.decode("latin-1")


def fitting(test, board):
    """The kernel for the tests that has the version of the board"""
    if not os.path.isdir(test):
        return test
    version = re.search(r"(?m)^# Linux/\S+ (\d+\.\d+)", configuration(board))
    path = os.path.join(test, version.group(1)) if version else ""
    if not os.path.isfile(path):
        sys.exit("FAIL: %s has no kernel like that of %s" % (test, board))
    return path


def exchange(tree, linux, dtb):
    """Puts another kernel and device tree in a boot.sd. If its own kernel has our loader, the new one gets it too."""
    old = tree["/images/kernel-1"]["data"]
    with open(linux, "rb") as f:
        tree["/images/kernel-1"]["data"] = kernel_file.pack(old, f.read()) if kernel_file.is_packed(old) else f.read()
    with open(dtb, "rb") as f:
        tree["/images/fdt-sg2002_licheervnano_sd"]["data"] = f.read()


def options(path):
    found = dict(re.findall(r"(?m)^CONFIG_(\w+)=(.*)$", configuration(path)))
    if len(found) < 100:
        sys.exit("FAIL: no configuration in %s" % path)
    return found


def differences(test, board):
    """The options of the test kernel that the board does not have"""
    allowed = re.compile("|".join(w.replace("*", ".*") for w in ADD + MORE + WITH_THEM + STRICTER))
    # A module and a part of the kernel can do the same. "n" and empty values are nothing.
    return [n for n, v in sorted(test.items()) if n not in board and v not in ('""', "0") and not allowed.fullmatch(n)]


def check(test, board):
    more = differences(options(test), options(board))
    if more:
        sys.exit("FAIL: the kernel for the tests can do more than that of the board: " + " ".join(more))


def main():
    if sys.argv[1:] == ["options"]:
        print("\n".join(["CONFIG_%s=y" % n for n in ADD + MORE] + ["# CONFIG_%s is not set" % n for n in LEAVE_OUT]))
    elif len(sys.argv) == 3:
        check(*sys.argv[1:])
        print("ok: the kernel for the tests has no option that the board does not have, except for the machine")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
