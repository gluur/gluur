#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Builds the U-Boot for uboot.py: the version of the board, with the start commands of its fip.bin, for a machine of QEMU.
#
#     images/nanokvm/tests/uboot.py commands FIP.BIN > COMMANDS
#     CROSS_COMPILE=riscv64-linux-gnu- images/nanokvm/tests/uboot.sh SOURCE COMMANDS OUT
#
# SOURCE is an unpacked copy of https://github.com/scpcom/u-boot, commit b9ac63687d64 (see soc/sg200x/boot/sources.conf). It is changed.
# HOST_INCLUDE and HOST_LIB name folders with the files of OpenSSL, if they are not in the usual place. The result is OUT/u-boot.bin.
set -euo pipefail
[ $# = 3 ] || { sed -n '2,/^set/s/^# \{0,1\}//p' "$0"; exit 2; }
source=$(cd "$1" && pwd) commands=$(realpath "$2")
mkdir -p "$3" && out=$(cd "$3" && pwd)
cd "$source"
grep -q loadenvcmd include/configs/qemu-riscv.h && { echo "this source was changed already" >&2; exit 1; }
export ARCH=riscv SOURCE_DATE_EPOCH=1796410910

# Our own command, which finds no display there
soc=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../soc" && pwd)
cp "$soc"/sg200x/boot/board/{gluur.c,screen.[ch]} "$soc"/common/boot-screen/*.[ch] board/emulation/qemu-riscv/
echo "obj-y += gluur.o screen.o screens.o picture.o" >> board/emulation/qemu-riscv/Makefile

# Not for QEMU: USB, fuses and clock records of the board
sed -i "/cvi_usb/d" drivers/Makefile Makefile
sed -i "/efuse/d" cmd/Makefile
sed -i "/board_save_time_record(TIME_RECORDS/d" arch/riscv/lib/bootm.c common/autoboot.c common/image.c
python3 -I - "$commands" <<'P'
import re
import sys

lines = open(sys.argv[1]).read().splitlines()
p = "include/configs/qemu-riscv.h"
s = open(p).read()
start = "#define CONFIG_EXTRA_ENV_SETTINGS \\\n"
quoted = ['\t"%s\\0" \\\n' % line.replace("\\", "\\\\").replace('"', '\\"') for line in lines if not line.startswith("bootcmd=")]
s = s.replace(start, start + '\t"showlogo=echo logo\\0" \\\n' + "".join(quoted))
s = s.replace("func(SCSI, scsi, 0) \\\n\tfunc(DHCP, dhcp, na)", "func(SCSI, scsi, 0)")
end = "#endif /* __CONFIG_H */"
# QEMU stops in larger transfers with DMA.
s = s.replace(end, """#define CONFIG_SYS_MMC_MAX_BLK_COUNT 1024
#define CONFIG_SYS_NS16550_REG_SIZE (-1)
#define CONFIG_ENV_SIZE 0x20000
#undef CONFIG_SYS_BOOTM_LEN
#define CONFIG_SYS_BOOTM_LEN (64 << 20)
""" + end)
# The board has none of these: U-Boot puts the device tree and the ramdisk elsewhere, at a multiple of 4096. Linux 7 needs that, with 8.
s, count = re.subn(r'\t"(fdt|initrd)_high=0xffffffffffffffff\\0" \\\n', "", s)
if count != 2:
    sys.exit("error: %d of 2 settings for places in memory" % count)
open(p, "w").write(s)
p = "drivers/mmc/pci_mmc.c"  # without ACPI
s = open(p).read()
s = re.sub(r"#include <(acpi|asm-generic|dm/acpi)[^\n]*\n", "", s)
s = re.sub(r"static int pci_mmc_acpi_fill_ssdt.*?\n}\n", "", s, flags=re.S)
s = re.sub(r"struct acpi_ops pci_mmc_acpi_ops = {.*?};\n", "", s, flags=re.S)
s = re.sub(r"[^\n]*pci_mmc_acpi_ops[^\n]*\n", "", s)
open(p, "w").write(s)
P
mk() {
	make -s O="$out" -j"$(nproc)" KCFLAGS=-Wno-error HOSTCFLAGS="${HOST_INCLUDE:+-I${HOST_INCLUDE//:/ -I}}" HOSTLDFLAGS="${HOST_LIB:+-L$HOST_LIB}" "$@"
}
mk qemu-riscv64_smode_defconfig
cat >> "$out/.config" <<C
CONFIG_BOOTDELAY=0
CONFIG_USE_BOOTCOMMAND=y
CONFIG_BOOTCOMMAND="$(sed -n 's/^bootcmd=//p' "$commands")"
# CONFIG_USE_PREBOOT is not set
# CONFIG_NET is not set
# CONFIG_VIRTIO_NET is not set
# CONFIG_CMD_CVI_UPDATE is not set
# CONFIG_CMD_CVI_SD_BOOT is not set
CONFIG_DM_SERIAL=y
CONFIG_SYS_NS16550=y
CONFIG_PCI=y
CONFIG_MMC=y
CONFIG_DM_MMC=y
CONFIG_MMC_PCI=y
CONFIG_MMC_WRITE=y
CONFIG_CMD_MMC=y
CONFIG_FAT_WRITE=y
CONFIG_MMC_SDHCI=y
CONFIG_MMC_SDHCI_SDMA=y
C
mk olddefconfig
mk u-boot.bin
sha256sum "$out/u-boot.bin"
