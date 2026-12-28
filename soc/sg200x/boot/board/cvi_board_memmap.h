/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Where things are in the 256 MB of memory. All stages of the boot loader use it, and
 * the names are those that their sources ask for.
 *
 *   0x80000000  OpenSBI, 512 KB, stays
 *   0x80200000  U-Boot, then the kernel in its place
 *   0x81800000  boot.sd while it loads, and before that the packed U-Boot
 *   0x8ab30000  picture for a screen, then video: only names for the kernel 5.10
 *   0x8fe00000  the last 2 MB: not for the kernel
 */
#ifndef GLUUR_BOARD_MEMMAP_H
#define GLUUR_BOARD_MEMMAP_H

/* The start of U-Boot has no prefix: its own makefiles read it. */
#define CONFIG_SYS_TEXT_BASE		0x80200000
#define CVIMMAP_CONFIG_SYS_INIT_SP_ADDR	0x82800000

#define CVIMMAP_DRAM_BASE		0x80000000
#define CVIMMAP_DRAM_SIZE		0x10000000
#define CVIMMAP_KERNEL_MEMORY_ADDR	0x80000000
#define CVIMMAP_KERNEL_MEMORY_SIZE	0xfe00000

#define CVIMMAP_MONITOR_ADDR		0x80000000
#define CVIMMAP_ATF_SIZE		0x80000
#define CVIMMAP_OPENSBI_SIZE		0x80000
#define CVIMMAP_OPENSBI_FDT_ADDR	0x80080000

#define CVIMMAP_FSBL_UNZIP_ADDR		0x81800000
#define CVIMMAP_FSBL_UNZIP_SIZE		0x1000000
#define CVIMMAP_UIMAG_ADDR		0x81800000
#define CVIMMAP_UIMAG_SIZE		0x1000000

/* In the command line of the kernel. */
#define CVIMMAP_BOOTLOGO_ADDR		0x8ab30000
#define CVIMMAP_BOOTLOGO_SIZE		0x7d0000
#define CVIMMAP_FRAMEBUFFER_ADDR	0x8ab30000
#define CVIMMAP_FRAMEBUFFER_SIZE	0x7d0000
#define CVIMMAP_ION_ADDR		0x8b300000
#define CVIMMAP_ION_SIZE		0x4b00000

/* The second core. We have no program for it. */
#define CVIMMAP_FSBL_C906L_START_ADDR	0x8fe00000
#define CVIMMAP_FREERTOS_ADDR		0x8fe00000
#define CVIMMAP_FREERTOS_SIZE		0x200000

#endif
