// SPDX-License-Identifier: BSD-3-Clause
/*
 * The virtual machine starts twice. The first time, the kernel crashes. It must
 * restart by itself, and the second start must find the log of the first.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "vm.h"

#define main trial
#include "trial.c"
#undef main

#define MARK "this line is from the first start"

/* Does the file have this text? */
static int has(const char *path, const char *text)
{
	static char b[0x40000];
	int fd = open(path, O_RDONLY, 0), n = 0, r;

	while (fd >= 0 && (r = read(fd, b + n, sizeof(b) - 1 - n)) > 0)
		n += r;
	close(fd);
	b[n] = 0;
	return strstr(b, text) != NULL;
}

int main(void)
{
	int fd;

	begin();
	mount("pstore", "/sys/fs/pstore", "pstore", 0, NULL);
	if (access("/sys/fs/pstore/console-ramoops-0", 0)) {
#ifdef TRIAL
		int mem = open("/dev/mem", O_RDWR | O_SYNC, 0);
		volatile u32 *page = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, mem, 0x8ff80000);

		line("page of the first messages", page[1], page[0] == 0x4c525447 && page[1] > 4096);
#endif
		say("%s, %d failed\n", MARK, bad);
		fd = open("/proc/sysrq-trigger", O_WRONLY, 0);
		write(fd, "c", 1);
		line("no crash", 0, 0);
		sleep(30);
	}
	line("log of the first start", 0, has("/sys/fs/pstore/console-ramoops-0", MARK ", 0 failed"));
	line("log of the crash", 0, has("/sys/fs/pstore/dmesg-ramoops-0", "sysrq"));
	/* The tool for the card finds it too, without pstore. */
	trial(2, (char *[]){ "trial", "log", NULL });
	end();
	return 0;
}
