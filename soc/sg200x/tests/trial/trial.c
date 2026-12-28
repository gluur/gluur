// SPDX-License-Identifier: BSD-3-Clause
/*
 * trial: for first starts of a kernel on a test card without a serial line. Runs
 * as root on any kernel of ours, also Linux 5.10. See README.md.
 *
 *   trial mark      fill the last megabyte of memory with a pattern
 *   trial check     after a restart: how much of the pattern is still there
 *   trial watchdog [N]  start the watchdog as the trial kernel does, and never feed
 *                   it: the card restarts after 86 seconds
 *   trial log       show what the last trial kernel said
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "nolibc.h"

typedef unsigned int u32;

#define LOG	0x8ff00000UL	/* pstore: 2 records of 128 KB, then the console */
#define LOG_SIZE 0x100000UL
#define PAGE_AT	0x80000		/* the page of the first messages */

static volatile unsigned char *map(unsigned long at, unsigned long size)
{
	int fd = open("/dev/mem", O_RDWR | O_SYNC, 0);
	void *p = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, at);

	if (fd < 0 || p == MAP_FAILED) {
		printf("cannot open the memory: %d\n", errno);
		exit(2);
	}
	return p;
}

static u32 word(volatile unsigned char *p)
{
	return *(volatile u32 *)p;
}

static void title(const char *name, const char *what, u32 n)
{
	char b[80];

	write(1, b, snprintf(b, sizeof(b), "===== %s: %s %u\n", name, what, n));
}

/* A ring: the oldest text starts at "start" if the ring is full. */
static void ring(const char *name, volatile unsigned char *data, u32 size, u32 start, u32 used)
{
	static char b[0x40000];
	u32 n = used < size ? used : size, i, o = 0;

	title(name, "bytes:", n);
	for (i = 0; i < n && i < sizeof(b); i++) {
		char c = data[used < size ? i : (start + i) % size];

		/* Memory can lose bits in a restart. */
		b[o++] = c == '\n' || c == '\t' || (c >= ' ' && c < 127) ? c : '?';
	}
	/* Line by line: in the test, this goes to the log of the kernel. */
	for (i = 0; i < o; i = n) {
		for (n = i; n < o && n - i < 800 && b[n] != '\n'; n++)
			;
		n += n < o;
		if (write(1, b + i, n - i) <= 0)
			break;
	}
	printf("\n");
}

static void pstore(const char *name, volatile unsigned char *p, u32 size)
{
	size -= 12;
	if (word(p) != 0x43474244 || word(p + 8) > size || word(p + 4) > size) {
		title(name, "nothing, size", word(p + 8));
		return;
	}
	ring(name, p + 12, size, word(p + 4), word(p + 8));
}

int main(int argc, char **argv)
{
	const char *what = argc > 1 ? argv[1] : "";
	volatile unsigned char *p;
	u32 i, bad = 0, from = 0, before = 0, areas = 0;

	if (!strcmp(what, "watchdog")) {
		volatile u32 *top = (volatile u32 *)map(0x03000000, 0x4000);
		volatile u32 *dog = (volatile u32 *)map(0x03010000, 0x1000);
		u32 n = argc > 2 ? (u32)atoi(argv[2]) : 15;

		if (n > 15 || (argc > 2 && (*argv[2] < '0' || *argv[2] > '9'))) {
			printf("N is 0 to 15\n");
			return 2;
		}

		printf("before: top 0x%x, clock 0x%x, watchdog 0x%x 0x%x\n",
		       top[2], top[0x801], dog[0], dog[1]);
		top[2] |= 0x100;
		top[0x801] |= 0x80;
		dog[1] = n << 4 | n;
		dog[0] = 0x11;
		dog[3] = 0x76;
		printf("started: 0x%x 0x%x, %u cycles of 25 MHz left\n", dog[0], dog[1], dog[2]);
		sleep(2);
		printf("two seconds later: %u\n", dog[2]);
		return 0;
	}
	p = map(LOG, LOG_SIZE);
	if (!strcmp(what, "mark")) {
		for (i = 0; i < LOG_SIZE; i += 4)
			*(volatile u32 *)(p + i) = i * 2654435761u;
		printf("done\n");
		return 0;
	}
	if (!strcmp(what, "check")) {
		for (i = 0; i < LOG_SIZE; i += 4)
			if (word(p + i) != i * 2654435761u) {
				bad++;
				/* Areas that are less than 256 bytes apart count as one. */
				if (before && i - before >= 256) {
					if (areas++ < 40)
						printf("0x%lx to 0x%lx\n", LOG + from, LOG + before - 1);
					before = 0;
				}
				if (!before)
					from = i;
				before = i + 4;
			}
		if (before) {
			areas++;
			printf("0x%lx to 0x%lx\n", LOG + from, LOG + before - 1);
		}
		printf("%u of %lu words are wrong, in %u areas\n", bad, LOG_SIZE / 4, areas);
		return bad != 0;
	}
	if (!strcmp(what, "log")) {
		if (word(p + PAGE_AT) == 0x4c525447) {
			u32 n = word(p + PAGE_AT + 4);

			ring("newest messages", p + PAGE_AT + 8, 4096 - 8, n % (4096 - 8), n);
		} else {
			title("newest messages", "nothing, size", 0);
		}
		pstore("crash 1", p, 0x20000);
		pstore("crash 2", p + 0x20000, 0x20000);
		pstore("all messages", p + 0x40000, 0x40000);
		return 0;
	}
	printf("trial mark | check | watchdog [N] | log\n");
	return 2;
}
