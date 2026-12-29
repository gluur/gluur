// SPDX-License-Identifier: BSD-3-Clause
/*
 * What the drivers wait for while Linux starts, before any module can answer:
 * PLLs that lock, power domains, commands of the IOMMUs and resets that end.
 * The registers are plain memory (see vm.dts). A third processor, that Linux
 * does not know, runs this program and changes them as the chip would. The
 * first processor comes here before it starts Linux.
 *
 * Copyright (c) 2026, The Gluur authors
 */
typedef unsigned int u32;

#define R(a)	(*(volatile u32 *)(unsigned long)((a) + 0x60000000u))

/* What the hardware says about itself. */
static const struct { u32 at, value; } start[] = {
	{ 0x20940224, 32 },				/* encryption: sizes, */
	{ 0x20940244, 208 },
	{ 0x20940680, 7 << 16 | 1 << 8 | 1 << 3 },	/* AES in GCM and CTR, */
	{ 0x2094068c, 1 << 2 | 1 << 0 },		/* SHA-1 and SHA-256, */
	{ 0x20940690, 1 << 1 | 1 << 0 },		/* HMAC with both, */
	{ 0x209406f0, 1 << 28 },			/* version */
	{ 0x20950014, 1 << 4 },				/* random numbers: ready */
	{ 0x20b80000, 0x0102 << 16 },			/* DMA: version, */
	{ 0x20b80030, 63 | 7 << 6 | 0x1ff << 12 | 63 << 21 },	/* channels, */
	{ 0x20b80034, 3 | 15 << 3 | 7 << 11 | 3 << 14 },	/* and its bus */
	{ 0x21480000, 0x01000010 },			/* EHCI: size, */
	{ 0x21480004, 1 },				/* one port, */
	{ 0x21480014, 1 << 12 },			/* halted */
	{ 0x214c0000, 0x10 },				/* OHCI: version, */
	{ 0x214c0034, 0x2edf },				/* length of a frame, */
	{ 0x214c0048, 1 },				/* one port */
	{ 0x2150c120, 0x5533330a },			/* DWC3: version, */
	{ 0x2150c140, 0x0020400a },			/* both roles, */
	{ 0x2150c14c, 0x10420085 },			/* endpoints */
	{ 0x21c70110, 0x51 },				/* Ethernet: version, */
	{ 0x21c70204, 0x1234 },				/* any register of the PHY */
	{ 0x21d10f08, 0xdeadbeef },			/* IOMMUs: no command */
	{ 0x21f4f008, 0xdeadbeef },
};

/* Bits that the hardware takes away when it is done. */
static const struct { u32 at, bits; } done[] = {
	{ 0x20940004, 0xffff0007 },			/* encryption */
	{ 0x21470000, 7 },				/* eMMC */
	{ 0x21480010, 1 << 1 },				/* EHCI */
	{ 0x214c0008, 1 },				/* OHCI */
	{ 0x2150c704, 1 << 30 },			/* DWC3 */
	{ 0x21c70200, 1 },				/* Ethernet: PHY, */
	{ 0x21c71000, 1 },				/* DMA */
};

static const u32 plls[] = { 0x20000004, 0x20000024, 0x20020004, 0x20068004 };

/*
 * Change a register only if no driver wrote it meanwhile. Many registers have
 * a mask in the upper half: the bits of the lower half that are written.
 */
static u32 take(u32 at, u32 clear, u32 set)
{
	volatile u32 *p = &R(at);
	u32 old, fail;

	do {
		asm volatile("ldxr %w0, %1" : "=r" (old), "+Q" (*p));
		asm volatile("stxr %w0, %w2, %1"
			     : "=&r" (fail), "+Q" (*p) : "r" ((old & ~clear) | set));
	} while (fail);
	return old;
}

/* The eMMC controller says to every command that no card answers. */
static void emmc(void)
{
	u32 command = R(0x2147002c);

	/* a driver clears bits by writing them */
	if (R(0x21470044))
		take(0x21470040, take(0x21470044, 0xffffffff, 0), 0);
	if (!(command & 1u << 31))
		return;
	take(0x2147002c, 1u << 31, 0);
	if (command & 1 << 21)		/* only to set the clock */
		return;
	take(0x21470040, 0, 1 << 8 | 1 << 2);
	/* interrupt 221, at the controller of QEMU */
	*(volatile u32 *)(0x08000200ul + 221 / 32 * 4) = 1u << 221 % 32;
}

static u32 masked(u32 at, u32 value)
{
	u32 new = take(at, 0xffffffff, 0);

	return (value & ~(new >> 16)) | (new & new >> 16);
}

static void iommu(u32 at)
{
	u32 command, status = R(at + 0x04);

	if (R(at + 0x08) == 0xdeadbeef)
		return;
	/* taken first: the next one may come as soon as something shows */
	command = take(at + 0x08, 0xffffffff, 0xdeadbeef);
	switch (command) {
	case 0: status |= 1 << 0; break;
	case 1: status &= ~(1 << 0); break;
	case 2: status |= 1 << 2; break;
	case 3: status &= ~(1 << 2); break;
	case 6: R(at + 0x04) = 0; R(at) = 0; return;
	}
	R(at + 0x04) = status;
}

#define N(a)	(sizeof(a) / sizeof((a)[0]))

void chip(void)
{
	u32 i, idle = 0, off = 0;

	for (;;) {
		for (i = 0; i < N(plls); i++)
			if (!(R(plls[i]) & 1 << 10))
				take(plls[i], 0xffff0000, 1 << 10);
		for (i = 0; i < N(done); i++)
			if (R(done[i].at) & done[i].bits)
				take(done[i].at, done[i].bits, 0);
		emmc();
		R(0x21480014) = R(0x21480010) & 1 ? 0 : 1 << 12;	/* EHCI runs */
		if (R(0x21f40014) & 1) {		/* the encoder stops */
			take(0x21f40014, 1, 0);
			take(0x21f4002c, 0, 1 << 2);
		}
		iommu(0x21d10f00);
		iommu(0x21f4f000);
		if (R(0x20838110)) {
			idle = masked(0x20838110, idle);
			R(0x20838120) = idle;
			R(0x20838128) = idle;
		}
		if (R(0x20838210)) {
			off = masked(0x20838210, off);
			R(0x20838230) = off;
		}
	}
}

void prepare(void)
{
	for (u32 i = 0; i < N(start); i++)
		R(start[i].at) = start[i].value;
}

asm(".section .start, \"ax\"\n"
    "	.globl _start\n"
    "_start: mov x20, x0\n"		/* the device tree, for Linux */
    "	ldr	x1, =_start\n"
    "	mov	sp, x1\n"
    "	bl	prepare\n"
    "	ldr	x0, =0xc4000003\n"	/* PSCI: start a processor */
    "	mov	x1, #2\n"
    "	adr	x2, 1f\n"
    "	mov	x3, #0\n"
    "	hvc	#0\n"
    "	mov	x0, x20\n"
    "	mov	x4, #0x40000000\n"	/* where QEMU has the start of Linux */
    "	br	x4\n"
    "1:	ldr	x1, =_start\n"
    "	mov	sp, x1\n"
    "	b	chip\n"
    "	.ltorg\n");
