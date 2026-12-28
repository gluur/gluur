// SPDX-License-Identifier: GPL-2.0-only
/*
 * Memory for the video drivers of the SG200x.
 *
 * Capture, scaling and encoder need large pieces of memory without gaps. They
 * take them from an area that the device tree reserves. This does the part of
 * ION that those drivers use; ION left the kernel in 5.11.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <linux/bitmap.h>
#include <linux/debugfs.h>
#include <linux/dma-map-ops.h>
#include <linux/list.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_reserved_mem.h>
#include <linux/platform_device.h>
#include <linux/seq_file.h>
#include <linux/sg200x.h>
#include <linux/slab.h>
#include <linux/vmalloc.h>

static DEFINE_MUTEX(vmem_lock);		/* everything below */
static LIST_HEAD(vmem_list);
static phys_addr_t vmem_base;
static unsigned long *vmem_map;		/* one bit for each page in use */
static unsigned long vmem_pages, vmem_used, vmem_peak;

/* A second, uncached address for memory that the kernel also has cached. */
static void *map_uncached(phys_addr_t paddr, unsigned long count)
{
	struct page **pages;
	unsigned long i;
	void *vaddr;

	pages = kvmalloc_array(count, sizeof(*pages), GFP_KERNEL);
	if (!pages)
		return NULL;
	for (i = 0; i < count; i++)
		pages[i] = pfn_to_page(PHYS_PFN(paddr) + i);
	vaddr = vmap(pages, count, VM_MAP, pgprot_writecombine(PAGE_KERNEL));
	kvfree(pages);
	return vaddr;
}

struct sg200x_vmem *sg200x_vmem_alloc(size_t size, bool cached, const char *name)
{
	unsigned long count, at;
	struct sg200x_vmem *mem;

	if (!size || size > SZ_1G)
		return ERR_PTR(-EINVAL);
	count = PHYS_PFN(PAGE_ALIGN(size));
	mem = kzalloc(sizeof(*mem), GFP_KERNEL);
	if (!mem)
		return ERR_PTR(-ENOMEM);

	mutex_lock(&vmem_lock);
	at = vmem_map ? bitmap_find_next_zero_area(vmem_map, vmem_pages, 0, count, 0)
		      : vmem_pages;
	if (at + count > vmem_pages || !vmem_map) {
		pr_err("sg200x-vmem: no room for %lu pages, %lu of %lu in use\n",
		       count, vmem_used, vmem_pages);
		goto no_memory;
	}
	mem->paddr = vmem_base + PFN_PHYS(at);
	mem->size = PFN_PHYS(count);
	mem->cached = cached;
	strscpy(mem->name, name ?: "anonymous");

	/* No old line of the cache may be written over the new contents. */
	sg200x_vmem_sync(mem->paddr, mem->size, DMA_FROM_DEVICE);
	mem->vaddr = cached ? phys_to_virt(mem->paddr) : map_uncached(mem->paddr, count);
	if (!mem->vaddr)
		goto no_memory;

	bitmap_set(vmem_map, at, count);
	vmem_used += count;
	vmem_peak = max(vmem_peak, vmem_used);
	list_add_tail(&mem->list, &vmem_list);
	mutex_unlock(&vmem_lock);
	return mem;

no_memory:
	mutex_unlock(&vmem_lock);
	kfree(mem);
	return ERR_PTR(-ENOMEM);
}
EXPORT_SYMBOL_GPL(sg200x_vmem_alloc);

void sg200x_vmem_free(struct sg200x_vmem *mem)
{
	unsigned long count;

	if (IS_ERR_OR_NULL(mem))
		return;
	count = PHYS_PFN(mem->size);
	if (!mem->cached)
		vunmap(mem->vaddr);
	mutex_lock(&vmem_lock);
	list_del(&mem->list);
	bitmap_clear(vmem_map, PHYS_PFN(mem->paddr - vmem_base), count);
	vmem_used -= count;
	mutex_unlock(&vmem_lock);
	kfree(mem);
}
EXPORT_SYMBOL_GPL(sg200x_vmem_free);

void sg200x_vmem_sync(phys_addr_t paddr, size_t size, enum dma_data_direction dir)
{
	if (dir == DMA_TO_DEVICE) {
		arch_sync_dma_for_device(paddr, size, DMA_TO_DEVICE);
		return;
	}
	/* Write back first: the ends can share a line with other data. */
	arch_sync_dma_for_device(paddr, size, DMA_BIDIRECTIONAL);
	arch_sync_dma_for_cpu(paddr, size, DMA_FROM_DEVICE);
}
EXPORT_SYMBOL_GPL(sg200x_vmem_sync);

static int vmem_show(struct seq_file *s, void *unused)
{
	unsigned long start, end, largest = 0;
	struct sg200x_vmem *mem;

	mutex_lock(&vmem_lock);
	for_each_clear_bitrange(start, end, vmem_map, vmem_pages)
		largest = max(largest, end - start);
	seq_printf(s, "total %lu kB\nused %lu kB\npeak %lu kB\nlargest free %lu kB\n",
		   vmem_pages << (PAGE_SHIFT - 10), vmem_used << (PAGE_SHIFT - 10),
		   vmem_peak << (PAGE_SHIFT - 10), largest << (PAGE_SHIFT - 10));
	list_for_each_entry(mem, &vmem_list, list)
		seq_printf(s, "%pa %8zu kB %s %s\n", &mem->paddr, mem->size >> 10,
			   mem->cached ? "cached  " : "uncached", mem->name);
	mutex_unlock(&vmem_lock);
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(vmem);

static int sg200x_vmem_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct reserved_mem *area;
	struct device_node *node;
	unsigned long *map, pages;

	node = of_parse_phandle(dev->of_node, "memory-region", 0);
	area = node ? of_reserved_mem_lookup(node) : NULL;
	of_node_put(node);
	if (!area)
		return dev_err_probe(dev, -EINVAL, "no memory-region\n");
	if (!PAGE_ALIGNED(area->base) || !PAGE_ALIGNED(area->size) ||
	    !pfn_valid(PHYS_PFN(area->base)) ||
	    !pfn_valid(PHYS_PFN(area->base + area->size - 1)))
		return dev_err_probe(dev, -EINVAL, "wrong memory-region\n");
	pages = PHYS_PFN(area->size);
	map = devm_bitmap_zalloc(dev, pages, GFP_KERNEL);
	if (!map)
		return -ENOMEM;

	mutex_lock(&vmem_lock);
	vmem_base = area->base;
	vmem_pages = pages;
	vmem_map = map;
	mutex_unlock(&vmem_lock);
	debugfs_create_file("sg200x-vmem", 0400, NULL, NULL, &vmem_fops);
	dev_info(dev, "%lu MB at %pa\n", pages >> (20 - PAGE_SHIFT), &vmem_base);
	return 0;
}

static const struct of_device_id sg200x_vmem_match[] = {
	{ .compatible = "gluur,sg200x-vmem" },
	{ }
};

static struct platform_driver sg200x_vmem_driver = {
	.probe = sg200x_vmem_probe,
	.driver = {
		.name = "sg200x-vmem",
		.of_match_table = sg200x_vmem_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(sg200x_vmem_driver);
