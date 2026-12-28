// SPDX-License-Identifier: GPL-2.0-only
/*
 * Only for the virtual machine. Some drivers have addresses of the chip in
 * their code. In the virtual machine the registers of the chip are plain
 * memory at another place; its device tree says so with "ranges", and this
 * does the same for those addresses. The test changes the name ioremap_prot to
 * vm_ioremap_prot in its copies of the drivers.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <linux/io.h>
#include <linux/module.h>

void __iomem *vm_ioremap_prot(phys_addr_t at, size_t size, pgprot_t prot);

void __iomem *vm_ioremap_prot(phys_addr_t at, size_t size, pgprot_t prot)
{
	return ioremap_prot(at < VM_REGISTERS_SIZE ? at + VM_REGISTERS : at, size, prot);
}
EXPORT_SYMBOL(vm_ioremap_prot);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Registers of the chip in a virtual machine");
