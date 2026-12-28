// SPDX-License-Identifier: BSD-3-Clause
// In the place of Linux in boot.sd: it prints what it got from U-Boot, and switches off.

static void sbi(long call, long value)
{
	register long a0 __asm__("a0") = value;
	register long a7 __asm__("a7") = call;

	__asm__ volatile("ecall" : "+r"(a0) : "r"(a7) : "a1", "memory");
}

static void print(const char *s)
{
	for (; *s; s++)
		sbi(1, *s);
}

static unsigned int big(const unsigned char *p)
{
	return (unsigned int)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3];
}

void start(long hart, const unsigned char *tree);
void start(long hart, const unsigned char *tree)
{
	const unsigned char *p = tree + big(tree + 8), *names = tree + big(tree + 12);
	const char *name, *want;
	unsigned int size;

	print(hart ? "gluur: wrong hart\n" : "gluur: kernel started\n");
	if (big(tree) != 0xd00dfeed)
		print("gluur: no device tree\n");
	else
		while (big(p) != 9) {
			if (big(p) == 1) {
				for (p += 4; *p; p++)
					;
				p = (const unsigned char *)(((unsigned long)p + 4) & ~3UL);
			} else if (big(p) == 3) {
				size = big(p + 4);
				name = (const char *)names + big(p + 8);
				p += 12;
				for (want = "bootargs"; *want && *want == *name; want++, name++)
					;
				if (!*want && !*name) {
					print("gluur: ");
					print((const char *)p);
					print("\n");
				}
				p += (size + 3) & ~3U;
			} else {
				p += 4;
			}
		}
	sbi(8, 0);
	for (;;)
		;
}
