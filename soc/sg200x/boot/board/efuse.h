/* SPDX-License-Identifier: BSD-3-Clause */
/* The one word of the fuses that the first stage reads: is signed or encrypted start required? */
#ifndef GLUUR_EFUSE_H
#define GLUUR_EFUSE_H

#define EFUSE_SCS_CONFIG_REG (SEC_EFUSE_BASE + 0x1a0)
#define BIT_TEE_SCS_ENABLE 2
#define BIT_BOOT_LOADER_ENCRYPTION 6

#endif
