// SPDX-License-Identifier: BSD-3-Clause
/*
 * The virtual machine starts twice. In the first start, no program opens the
 * watchdog: the driver feeds it only until the limit. In the second, one does.
 * The registers are plain memory, so nothing restarts the machine by itself.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "vm.h"

#define SECOND 0x32646e32

static volatile u32 *dog;

/* Clears the register that feeds the watchdog. Is it written again? */
static int fed(void)
{
	dog[3] = 0;
	sleep(3);
	return dog[3] == 0x76;
}

int main(void)
{
	volatile u32 *top;
	int mem, fd;

	begin();
	mem = open("/dev/mem", O_RDWR | O_SYNC, 0);
	dog = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, mem, 0x93010000);
	top = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, mem, 0x93000000);
	line("bit in the top registers", top[2], top[2] & 0x100);
	line("the driver feeds", dog[3], fed());
	/* A word that nothing else uses tells which start this is. */
	if (dog[0x200] != SECOND) {
		/* The test sets watchdog.open_timeout=10. */
		sleep(12);
		line("nobody opened it: no more food", dog[3], !fed());
		say("first start: %d failed\n", bad);
		if (bad) {
			end();
			return 0;
		}
		dog[0x200] = SECOND;
		reboot(LINUX_REBOOT_CMD_RESTART);
	}
	fd = open("/dev/watchdog", O_WRONLY, 0);
	line("a program opens it", fd, fd >= 0);
	sleep(12);
	/* The limit must not matter any more. */
	line("still running after the limit", dog[0], dog[0] & 1);
	dog[3] = 0;
	write(fd, "\n", 1);
	line("the program feeds", dog[3], dog[3] == 0x76);
	close(fd);
	sleep(2);
	line("the program ends without a word: no more food", dog[3], !fed());
	fd = open("/dev/watchdog", O_WRONLY, 0);
	write(fd, "V", 1);
	close(fd);
	line("the program says goodbye: it stops", dog[3], !fed());
	end();
	return 0;
}
