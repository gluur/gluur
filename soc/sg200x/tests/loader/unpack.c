// SPDX-License-Identifier: BSD-3-Clause
// unpack KERNEL IMAGE: unpacks as the loader does, on this computer. The input ends right
// before a page that nobody may read, and the output right before one that nobody may write.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>

int unpack(const unsigned char *start);

static unsigned long pages(unsigned long n)
{
	return (n + 4095) & ~4095UL;
}

// A place of n bytes with a closed page behind it
static unsigned char *place(unsigned long n)
{
	unsigned char *p = mmap(0, pages(n) + 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);

	if (p == MAP_FAILED || mprotect(p + pages(n), 4096, PROT_NONE))
		exit(2);
	return p + pages(n) - n;
}

static unsigned char *whole(const char *name, unsigned long *n)
{
	FILE *f = fopen(name, "rb");
	unsigned char *p;

	if (!f || fseek(f, 0, SEEK_END))
		exit(2);
	*n = ftell(f);
	rewind(f);
	p = place(*n);
	if (fread(p, 1, *n, f) != *n)
		exit(2);
	fclose(f);
	return p;
}

int main(int count, char **args)
{
	unsigned long n, size, i, at, wrong = 0, *head;
	unsigned char *kernel, *image, *out, *cut, old[3];
	int tries;
	clock_t begin;

	if (count != 3)
		return 2;
	kernel = whole(args[1], &n);
	image = whole(args[2], &size);
	head = (unsigned long *)(kernel + 16);
	out = place(size);
	at = head[0];
	head[3] = (unsigned long)out;
	begin = clock();
	if (head[2] != size || !unpack(kernel) || memcmp(out, image, size)) {
		puts("FAIL: the kernel is another one after unpacking");
		return 1;
	}
	printf("%lu bytes from %lu, %ld ms\n", size, n, (clock() - begin) * 1000 / CLOCKS_PER_SEC);

	// Smaller parts of it, changed in three places, and ended too early. Most of it must be refused, and none may crash.
	n = 200000;
	cut = place(at + n);
	srand(1);
	for (tries = 0; tries < 20000; tries++) {
		unsigned long *h = (unsigned long *)(cut + 16), length = 9 + rand() % (tries % 10 ? 4000 : n - 9);
		unsigned char *start = cut + n - length;
		unsigned int block = length - 8;

		start = (unsigned char *)((unsigned long)start & ~7UL); // the numbers in front want an even address
		length = cut + at + n - start - at;
		block = length - 8;
		h = (unsigned long *)(start + 16);
		memcpy(start, kernel, at + length);
		memcpy(start + at + 4, &block, 4);
		h[1] = length;
		h[2] = tries % 3 ? size : (unsigned long)rand() % 60000;
		h[3] = (unsigned long)out + size - h[2];
		for (i = 0; i < 3; i++) {
			old[i] = rand();
			start[at + 8 + rand() % (length - 8)] = old[i];
		}
		wrong += !unpack(start);
	}
	printf("%lu of %d damaged ones refused, none wrote or read outside\n", wrong, tries);
	return wrong < 19000;
}
