// SPDX-License-Identifier: GPL-2.0
/*
 * The hardware that the virtual machine does not have, as far as the drivers
 * wait for it. Only for tests. The registers are plain memory, and a thread
 * looks at them and does what the chip would do:
 *
 * - the LT6911C, behind an I2C controller of its own, with the timings of a
 *   signal. It answers only while a driver has opened its registers;
 * - the IOMMUs: their tables are really followed. They take commands from
 *   chip.c, which also answers what the drivers wait for at the start;
 * - the camera interface: fills pictures while it is on;
 * - the encoder: "encodes" by turning the bits of the first page around.
 *
 * This is our reading of Rockchip's drivers, not of the chip.
 *
 * Parameters, all can be written at any time:
 *   mode    0: no signal, 1: 1920x1080, 2: 1280x720
 *   dead    1: the encoder does not answer
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>

static int mode = 1;
module_param(mode, int, 0644);
static bool dead;
module_param(dead, bool, 0644);
/* What the test looks at: frames, jobs, and addresses that led nowhere. */
static unsigned int frames, jobs, lost;
module_param(frames, uint, 0444);
module_param(jobs, uint, 0444);
module_param(lost, uint, 0444);

/* ---- the LT6911C ---- */

static u8 chip[0x10000], page;

static void put(unsigned int reg, unsigned int value)
{
	chip[reg] = value >> 8;
	chip[reg + 1] = value;
}

/* half the pixels in a line, as the chip counts */
static void signal_is(unsigned int khz, unsigned int w, unsigned int hf, unsigned int hs,
		      unsigned int hb, unsigned int h, unsigned int vf, unsigned int vs,
		      unsigned int vb)
{
	chip[0xb8b1] = khz >> 16;
	put(0xb8b2, khz);
	put(0xd28b, w);
	put(0xd29c, hf);
	put(0xd294, hs);
	put(0xd298, hb);
	put(0xd289, w + hf + hs + hb);
	put(0xd296, h);
	chip[0xd288] = vf;
	chip[0xd286] = vs;
	chip[0xd287] = vb;
	put(0xd29e, h + vf + vs + vb);
}

static int xfer(struct i2c_adapter *a, struct i2c_msg *msgs, int num)
{
	static u8 at;
	int i, j;

	switch (mode) {
	case 1: signal_is(74250, 960, 44, 22, 74, 1080, 4, 5, 36); break;
	case 2: signal_is(37125, 640, 55, 20, 110, 720, 5, 5, 20); break;
	default: signal_is(0, 0, 0, 0, 0, 0, 0, 0, 0);
	}
	chip[0xa000] = 0x16;
	chip[0xa001] = 0x05;

	for (i = 0; i < num; i++) {
		if (msgs[i].addr != 0x2b)
			return -ENXIO;
		for (j = 0; j < msgs[i].len; j++) {
			if (msgs[i].flags & I2C_M_RD) {
				/* closed: its own program has the registers */
				msgs[i].buf[j] = chip[0x80ee] ? chip[page << 8 | at] : 0xff;
				at++;
			} else if (!j) {
				at = msgs[i].buf[0];
			} else {
				if (at == 0xff)
					page = msgs[i].buf[j];
				else
					chip[page << 8 | at] = msgs[i].buf[j];
				at++;
			}
		}
	}
	return num;
}

static u32 what(struct i2c_adapter *a)
{
	return I2C_FUNC_I2C | I2C_FUNC_SMBUS_EMUL;
}

static const struct i2c_algorithm algo = { .xfer = xfer, .functionality = what };
static struct i2c_adapter adapter = {
	.owner = THIS_MODULE, .name = "gluur-parts", .algo = &algo,
};

/* ---- the chip ---- */

struct block {
	void __iomem *io;
	int irq;
};
static struct block vicap, vicap_mmu, encoder, encoder_mmu;
static struct task_struct *thread;

/* Follow the tables of the IOMMU, as the hardware does. */
static void *memory(struct block *mmu, u32 iova)
{
	u32 *table, entry;

	if (!(readl(mmu->io + 0x04) & 1))
		goto nowhere;
	entry = readl(mmu->io + 0x00);
	table = phys_to_virt(entry & 0xfffff000);
	entry = READ_ONCE(table[iova >> 22]);
	if (!(entry & 1))
		goto nowhere;
	table = phys_to_virt(entry & 0xfffff000);
	entry = READ_ONCE(table[iova >> 12 & 0x3ff]);
	if (!(entry & 1))
		goto nowhere;
	return phys_to_virt(entry & 0xfffff000) + (iova & 0xfff);
nowhere:
	pr_info("gluur-parts: address %#x leads nowhere\n", iova);
	lost++;
	return NULL;
}

static void fire(struct block *b)
{
	irq_set_irqchip_state(b->irq, IRQCHIP_STATE_PENDING, true);
}

static void vicap_step(void)
{
	static unsigned long next, clear;
	static bool second;
	void __iomem *io = vicap.io + 0x200;
	u32 size, line;
	u8 *p;

	if (clear && time_after(jiffies, clear)) {
		writel(0, io + 0x78);
		clear = 0;
	}
	if (!(readl(io + 0x00) & BIT(0)) || !(readl(vicap.io) & BIT(20)) || !(readl(io + 0x20) & 1)) {
		next = jiffies + HZ / 20;
		second = false;
		return;
	}
	if (time_before(jiffies, next))
		return;
	next = jiffies + HZ / 20;
	frames++;
	size = readl(io + 0xa0);
	line = readl(io + 0x34) & 0xfffff;
	/* the number of the picture in the first and in the last pixel */
	p = memory(&vicap_mmu, readl(io + (second ? 0x28 : 0x24)));
	if (p)
		*(u32 *)p = frames;
	p = memory(&vicap_mmu, readl(io + (second ? 0x28 : 0x24)) +
		   line * ((size >> 16) - 1) + (size & 0xffff) * 2 - 4);
	if (p)
		*(u32 *)p = frames;
	writel(BIT(second ? 9 : 8), io + 0x78);
	second = !second;
	clear = jiffies + HZ / 100;
	fire(&vicap);
}

static void encoder_step(void)
{
	u32 *from, *to, i;

	if (readl(encoder.io + 0x28)) {
		writel(0, encoder.io + 0x28);
		writel(0, encoder.io + 0x2c);
	}
	if (!readl(encoder.io + 0x10))
		return;
	writel(0, encoder.io + 0x10);
	if (dead)
		return;
	jobs++;
	from = memory(&encoder_mmu, readl(encoder.io + 0x280));
	to = memory(&encoder_mmu, readl(encoder.io + 0x2b0));
	for (i = 0; from && to && i < 1024; i++)
		to[i] = ~from[i];
	writel(4096, encoder.io + 0x4000);
	writel(BIT(0), encoder.io + 0x2c);
	fire(&encoder);
}

static int run(void *data)
{
	while (!kthread_should_stop()) {
		vicap_step();
		encoder_step();
		usleep_range(20, 50);
	}
	return 0;
}

static int find(struct block *b, const char *path)
{
	struct device_node *np = of_find_node_by_path(path);

	if (!np)
		return -ENODEV;
	b->io = of_iomap(np, 0);
	b->irq = of_irq_get(np, 0);
	of_node_put(np);
	return b->io && b->irq > 0 ? 0 : -ENXIO;
}

static int probe(struct platform_device *pdev)
{
	struct device_node *np;
	void __iomem *gpio;
	int r;

	r = find(&vicap, "/video-capture@21d10000") ?: find(&vicap_mmu, "/iommu@21d10f00") ?:
	    find(&encoder, "/rkvenc@21f40000") ?: find(&encoder_mmu, "/iommu@21f4f000");
	if (r)
		return r;

	/* The computer is connected: GPIO4 PA6 is high. */
	np = of_find_node_by_path("/pinctrl/gpio@21800000");
	gpio = of_iomap(np, 0);
	of_node_put(np);
	writel(BIT(6), gpio + 0x50);
	writel(BIT(6), gpio + 0x70);
	iounmap(gpio);

	thread = kthread_run(run, NULL, "gluur-parts");
	if (IS_ERR(thread))
		return PTR_ERR(thread);
	adapter.dev.parent = &pdev->dev;
	adapter.dev.of_node = pdev->dev.of_node;
	return i2c_add_adapter(&adapter);
}

static const struct of_device_id ids[] = { { .compatible = "gluur,test-i2c" }, {} };
static struct platform_driver parts = {
	.driver = { .name = "gluur-parts", .of_match_table = ids, .suppress_bind_attrs = true },
	.probe = probe,
};
/* It stays: the drivers above it cannot go away. */
builtin_platform_driver(parts);

MODULE_DESCRIPTION("Parts of an RV1126B for tests");
MODULE_LICENSE("GPL");
