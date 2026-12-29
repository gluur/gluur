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
 * - the encryption: does the work with the functions of Linux, but refuses a
 *   description that Rockchip's driver would not make;
 * - the encoder: "encodes" by turning the bits of the first page around.
 *
 * This is our reading of Rockchip's drivers, not of the chip.
 *
 * Parameters, all can be written at any time:
 *   mode    0: no signal, 1: 1920x1080, 2: 1280x720
 *   dead    1: the encoder does not answer, 2: the encryption does not
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <crypto/aes.h>
#include <crypto/gf128hash.h>
#include <crypto/sha1.h>
#include <crypto/sha2.h>
#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>
#include <linux/unaligned.h>

static int mode = 1;
module_param(mode, int, 0644);
static int dead;
module_param(dead, int, 0644);
/* What the test looks at: frames, jobs, and addresses that led nowhere. */
static unsigned int frames, jobs, lost, crypts, hashes;
module_param(frames, uint, 0444);
module_param(jobs, uint, 0444);
module_param(lost, uint, 0444);
module_param(crypts, uint, 0444);
module_param(hashes, uint, 0444);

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
static struct block vicap, vicap_mmu, encoder, encoder_mmu, crypto;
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
	if (dead == 1)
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

/* A description of the encryption, as 64 words */
#define PIECE(t, i)	((t) + 8 + 6 * (i))

/* AES. The answer is the bits of the status. */
static u32 aes(u32 *t)
{
	static struct ghash_ctx sum;
	static struct ghash_key hash_key;
	static u64 extra;	/* additional data of the message that is open */
	struct aes_enckey key;
	u8 counter[16], pad[16], *context = phys_to_virt(t[57]);
	u32 c = t[1], mode = c >> 8 & 15;
	bool gcm = mode == 8, aad = c & BIT(3), decrypt = c & BIT(2);
	u64 total = 0, *length = phys_to_virt(t[5]);
	int used = 0;

	if ((c & 0x33) || (mode != 3 && !gcm) || !(c & BIT(14)) || (c >> 12 & 3) > 2 ||
	    (c >> 19 & 31) != (gcm ? 12 : 16) || (aad && !gcm))
		return BIT(3);
	if (aes_prepareenckey(&key, phys_to_virt(t[3]), 16 + 8 * (c >> 12 & 3)))
		return BIT(3);
	memcpy(counter, phys_to_virt(t[4]), 16);
	if (gcm)
		put_unaligned_be32(2, counter + 12);
	if (gcm && aad) {
		memset(pad, 0, 16);
		aes_encrypt(&key, pad, pad);
		ghash_preparekey(&hash_key, pad);
		ghash_init(&sum, &hash_key);
		memset(context, 0xa5, 32);
	} else if (gcm && memchr_inv(context, 0xa5, 32)) {
		return BIT(3);	/* where is the state? */
	}

	for (;; t = phys_to_virt(t[63])) {
		if (!!(t[1] & BIT(15)) != !t[63] || !!(t[1] & BIT(31)) != !t[63])
			return BIT(3);
		for (int i = 0; i < 8 && PIECE(t, i)[0]; i++) {
			u32 *p = PIECE(t, i), size = p[0];
			u8 *from = phys_to_virt(p[2]), *to = phys_to_virt(p[5]);

			if (total % 16)
				return BIT(4);	/* a part of a block in the middle */
			total += size;
			if (aad) {
				if (p[3] || p[5])
					return BIT(1);
				ghash_update(&sum, from, size);
				continue;
			}
			if (p[3] != size)
				return BIT(1);
			if (gcm && decrypt)
				ghash_update(&sum, from, size);
			for (u32 j = 0; j < size; j++, used = (used + 1) % 16) {
				if (!used) {
					aes_encrypt(&key, pad, counter);
					for (int k = 15; k >= (gcm ? 12 : 0) && !++counter[k]; k--)
						;
				}
				to[j] = from[j] ^ pad[used];
			}
			if (gcm && !decrypt)
				ghash_update(&sum, to, size);
		}
		if (!t[63])
			break;
	}
	if (!gcm)
		return BIT(0);
	memset(pad, 0, 16);
	ghash_update(&sum, pad, -total & 15);
	if (aad) {
		extra = total;
		return length[1] == total ? BIT(0) : BIT(4);
	}
	if (length[0] != total || length[1] != extra)
		return BIT(4);
	put_unaligned_be64(extra * 8, pad);
	put_unaligned_be64(total * 8, pad + 8);
	ghash_update(&sum, pad, 16);
	ghash_final(&sum, pad);
	put_unaligned_be32(1, counter + 12);
	aes_encrypt(&key, counter, counter);
	for (int i = 0; i < 16; i++)
		((u8 *)phys_to_virt(t[7]))[i] = pad[i] ^ counter[i];
	return BIT(0);
}

static u32 hash(u32 *t)
{
	struct hmac_sha256_ctx h256;
	struct hmac_sha1_ctx h1;
	struct sha256_ctx s256;
	struct sha1_ctx s1;
	u32 c = t[1], algo = c >> 24 & 15;
	bool hmac = c & BIT(29);
	u8 *key = phys_to_virt(t[3]), *result = phys_to_virt(t[6]);
	u64 total = 0;

	if ((c & 3) != 1 || !(c & BIT(7)) || !(c & BIT(14)) || (algo && algo != 2) ||
	    memchr_inv(key + 64, 0, 64))
		return BIT(3);
	sha1_init(&s1);
	sha256_init(&s256);
	hmac_sha1_init_usingrawkey(&h1, key, 64);
	hmac_sha256_init_usingrawkey(&h256, key, 64);
	for (;; t = phys_to_virt(t[63])) {
		if (!!(t[1] & BIT(15)) != !t[63] || !!(t[1] & BIT(31)) != !t[63])
			return BIT(3);
		for (int i = 0; i < 8 && PIECE(t, i)[0]; i++) {
			u32 *p = PIECE(t, i);
			u8 *from = phys_to_virt(p[2]);

			if (total % 64)
				return BIT(4);
			total += p[0];
			sha1_update(&s1, from, p[0]);
			sha256_update(&s256, from, p[0]);
			hmac_sha1_update(&h1, from, p[0]);
			hmac_sha256_update(&h256, from, p[0]);
		}
		if (!t[63])
			break;
	}
	if (algo && hmac)
		hmac_sha256_final(&h256, result);
	else if (algo)
		sha256_final(&s256, result);
	else if (hmac)
		hmac_sha1_final(&h1, result);
	else
		sha1_final(&s1, result);
	return BIT(0);
}

/*
 * A driver clears bits of the status by writing them, which changes nothing in
 * plain memory. So the status has one bit more, that no driver writes: without
 * it the driver has seen the status. Until then there is no other interrupt.
 */
#define UNSEEN	BIT(30)

static int crypto_step(void)
{
	u32 part, status;
	u32 *t;

	for (int st = 0x214; st <= 0x234; st += 0x20) {
		status = readl(crypto.io + st);
		if (status & UNSEEN)
			return -EBUSY;
		if (status)
			writel(0, crypto.io + st);
	}
	part = readl(crypto.io + 0x204) & 3;
	if (!part || dead == 2)
		return -EAGAIN;
	t = phys_to_virt(readl(crypto.io + 0x200));
	writel(0, crypto.io + 0x204);
	if (part == 1) {
		crypts++;
		status = aes(t);
	} else {
		hashes++;
		status = part == 2 ? hash(t) : BIT(3);
	}
	writel(status | UNSEEN, crypto.io + (part == 1 ? 0x214 : 0x234));
	fire(&crypto);
	return 0;
}

static int run(void *data)
{
	while (!kthread_should_stop()) {
		vicap_step();
		encoder_step();
		if (!crypto_step())
			continue;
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
	    find(&encoder, "/rkvenc@21f40000") ?: find(&encoder_mmu, "/iommu@21f4f000") ?:
	    find(&crypto, "/crypto@20940000");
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
