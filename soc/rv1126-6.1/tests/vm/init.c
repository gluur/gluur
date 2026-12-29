// SPDX-License-Identifier: BSD-3-Clause
/*
 * The first and only program of the virtual machine: looks at what the kernel
 * made. The machine has nothing of the chip.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "vm.h"

static const char *const idle[] = {
	"timer", /* starts before there are drivers */
};

int main(void)
{
	static const char *const files[] = {
		"/dev/mpp_service", "/dev/dma_heap/system", "/dev/loop-control",
		"/sys/kernel/config/usb_gadget",
	};

	begin();
	mount("config", "/sys/kernel/config", "configfs", 0, NULL);
	for (unsigned int i = 0; i < sizeof(files) / sizeof(files[0]); i++) {
		int r = access(files[i], 0);

		line(files[i], r, r == 0);
	}
	/* Long enough for a task that hangs. */
	sleep(30);
	bound(idle, sizeof(idle) / sizeof(idle[0]));
	show("/proc/interrupts");
	show("/proc/meminfo");
	end();
	return 0;
}
