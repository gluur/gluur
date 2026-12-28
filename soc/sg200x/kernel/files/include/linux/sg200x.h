/* SPDX-License-Identifier: GPL-2.0-only */
/* Copyright (c) 2026, The Gluur authors */
#ifndef _LINUX_SG200X_H
#define _LINUX_SG200X_H

#include <linux/dma-direction.h>
#include <linux/types.h>

/* One word of the eFuses; offset is a multiple of 4 below 0x100. */
int sg200x_efuse_read(unsigned int offset, u32 *value);

struct sg200x_vmem {
	phys_addr_t paddr;
	void *vaddr;
	size_t size;
	bool cached;
	char name[32];
	struct list_head list;
};

struct sg200x_vmem *sg200x_vmem_alloc(size_t size, bool cached, const char *name);
void sg200x_vmem_free(struct sg200x_vmem *mem);

/* For memory that has a cached address. FROM_DEVICE: before the CPU reads. */
void sg200x_vmem_sync(phys_addr_t paddr, size_t size, enum dma_data_direction dir);

#endif
