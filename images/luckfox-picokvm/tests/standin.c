// SPDX-License-Identifier: BSD-3-Clause
// In the place of Linux for uboot.py, on the machine vexpress-a15 of QEMU: it prints which system it is and what U-Boot told it.
// First in the file, so first in memory: -fno-toplevel-reorder
__asm__(".text\n.globl _start\n_start:\n\tldr sp, =0x90000000\n\tb start\n\t.ltorg\n");

#define UART ((volatile unsigned int *)0x1c090000)

static void print(const char *s)
{
	for (; *s; s++)
		*UART = *(const unsigned char *)s;
}

static unsigned int big(const unsigned char *p)
{
	return (unsigned int)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3];
}

void start(unsigned int zero, unsigned int machine, const unsigned char *tree);
void start(unsigned int zero, unsigned int machine, const unsigned char *tree)
{
	const unsigned char *p = tree + big(tree + 8), *names = tree + big(tree + 12);
	const char *name, *want;
	unsigned int size;

	(void)machine;
	print(zero ? "\nstandin: wrong registers\n" : "\nDescription:  system " SYSTEM "\n");
	while (big(tree) == 0xd00dfeed && big(p) != 9) {
		if (big(p) == 1) {
			for (p += 4; *p; p++)
				;
			p = (const unsigned char *)(((unsigned int)p + 4) & ~3U);
		} else if (big(p) == 3) {
			size = big(p + 4);
			name = (const char *)names + big(p + 8);
			p += 12;
			for (want = "bootargs"; *want && *want == *name; want++, name++)
				;
			if (!*want && !*name) {
				print("Kernel command line: ");
				print((const char *)p);
				print("\n");
			}
			p += (size + 3) & ~3U;
		} else {
			p += 4;
		}
	}
	for (;;)
		;
}
