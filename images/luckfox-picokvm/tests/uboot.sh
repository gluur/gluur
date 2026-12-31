#!/bin/bash
# SPDX-License-Identifier: BSD-3-Clause
# Builds the U-Boot for uboot.py: the source and the patches of the board, for the machine vexpress-a15 of QEMU.
#
#     images/luckfox-picokvm/tests/uboot.sh SOURCE OUT
#
# SOURCE is a copy of sysdrv/source/uboot/u-boot (see soc/rv1106/boot/sources.conf) without our patches. It is changed.
# CROSS_COMPILE is the compiler, HOST_INCLUDE and HOST_LIB name folders with the files of OpenSSL. The result is OUT/u-boot.
#
# Rockchip's version was not made for other machines any more. What stops it is put right here; the commands and the code that loads a kernel stay
# as they are.
set -euo pipefail
[ $# = 2 ] || { sed -n '2,/^set/s/^# \{0,1\}//p' "$0"; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
source=$(cd "$1" && pwd)
mkdir -p "$2" && out=$(cd "$2" && pwd)
cd "$source"
[ ! -e arch/arm/include/asm/arch ] || { echo "this source was changed already" >&2; exit 1; }
for p in "$here"/../../../soc/rv1106/boot/patches/*.patch; do patch -p1 -s -F0 < "$p"; done
ln -s arch-rockchip arch/arm/include/asm/arch
python3 -I - "$here" <<'P'
import re
import sys


def change(path, *pairs):
    with open(path) as f:
        text = f.read()
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit("error: %s has %d times %r" % (path, text.count(old), old))
        text = text.replace(old, new)
    with open(path, "w") as f:
        f.write(text)


# The old way to drive an MMC controller, which this machine needs
change("drivers/mmc/mmc.c",
       ("#if !CONFIG_IS_ENABLED(DM_MMC)\nstatic void mmc_set_ios(struct mmc *mmc)", "#if 0\nstatic void mmc_set_ios(struct mmc *mmc)"),
       ("static const unsigned int sd_au_size[]", """static void mmc_set_ios(struct mmc *mmc)
{
	if (mmc->cfg->ops->set_ios)
		mmc->cfg->ops->set_ios(mmc);
}
static bool mmc_card_busy(struct mmc *mmc) { return mmc->cfg->ops->card_busy(mmc); }
static bool mmc_can_card_busy(struct mmc *mmc) { return !!mmc->cfg->ops->card_busy; }
static int mmc_set_enhanced_strobe(struct mmc *mmc) { return -ENOTSUPP; }

static const unsigned int sd_au_size[]"""),
       ("->execute_tuning(mmc, opcode)", "->execute_tuning((void *)mmc, opcode)"))
# The start command of the board: only that part of it that matters here
with open("include/configs/evb_rv1106.h") as f:
    board = f.read()
lines = re.search(r"#define CONFIG_BOOTCOMMAND \\\n((?:[^\n]*\\\n)*[^\n]*\n)", board).group(1)
if lines.count("gluur_go") != 2:
    sys.exit("error: the start command of the board does not run gluur_go")
with open("include/configs/vexpress_common.h") as f:
    text = f.read()
text, count = re.subn(r"#define CONFIG_BOOTCOMMAND(?:[^\n]*\\\n)+[^\n]*\n", "", text)
# This machine has its memory at 0x80000000.
lines = re.sub(r"0x0([123][0-9a-f]{6})\b", r"0x8\1", lines)
more = """
#undef CONFIG_BOOTCOMMAND
#define CONFIG_BOOTCOMMAND \\
	"setenv devnum 0; " \\
%s
#define COUNTER_FREQUENCY 24000000
#undef CONFIG_SYS_BOOTM_LEN
#define CONFIG_SYS_BOOTM_LEN (64 << 20)
#undef CONFIG_SYS_CBSIZE
#define CONFIG_SYS_CBSIZE 1024
#undef CONFIG_SYS_MAXARGS
#define CONFIG_SYS_MAXARGS 64
""" % lines
at = text.rindex("#endif")
with open("include/configs/vexpress_common.h", "w") as f:
    f.write(text[:at] + more + text[at:])
P
sed -i '/atags.o/d' cmd/Makefile
# Only commands that nobody uses here call these.
cat >> lib/string.c <<'C'

void serial_clear(void) {}
int if_typename_to_iftype(const char *name) { return -1; }
unsigned long blk_erase_devnum(int type, int dev, unsigned long start, unsigned long count) { return 0; }
int fdtdec_get_addr_size_auto_noparent(const void *blob, int node, const char *name, int index, void *size, int translate) { return -1; }
C
mk() {
	make -s O="$out" -j"${JOBS:-4}" ARCH=arm CC="${CROSS_COMPILE}gcc -mfloat-abi=soft" \
		KCFLAGS="-Wno-error -DCONFIG_DEBUG_UART_BASE=0 -DCONFIG_ROCKCHIP_BOOT_MODE_REG=0 -DCONFIG_SYS_MALLOC_F_LEN=0 -DSZ_1K=1024" \
		HOSTCFLAGS="-O2 -fcommon ${HOST_INCLUDE:+-I${HOST_INCLUDE//:/ -I}}" HOSTLDFLAGS="${HOST_LIB:+-L$HOST_LIB}" "$@"
}
mk vexpress_ca15_tc2_defconfig
cat >> "$out/.config" <<'C'
CONFIG_BOOTDELAY=0
CONFIG_FIT=y
# CONFIG_CMD_NET is not set
# CONFIG_SYSMEM is not set
# CONFIG_BIDRAM is not set
C
cat "$here/../../../soc/rv1106/boot/gluur.config" >> "$out/.config"
mk olddefconfig
mk u-boot
sha256sum "$out/u-boot"
