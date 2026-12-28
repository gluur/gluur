// SPDX-License-Identifier: BSD-3-Clause
/*
 * The first and only program of the virtual machine: loads the drivers of the
 * chip, looks at what they make, and removes them again. The registers are plain
 * memory there, so a driver that waits for the chip gives up. This tests that
 * they fit the kernel and do no harm.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "vm.h"

static const char *const modules[] = {
#include "modules.h"
};
/* A receiver, a bridge and a capture device with a signal. It stays. */
static const char *const parts[] = { "gluur-parts mode=1" };
static const char *const idle[] = {
	/* These have no driver on a board either, see common/check_dt.py. */
	"arm-pmu", "ff000000.syscon:reboot-mode", "ff3c0000.saradc",
	/* The first two start before there are drivers, the third is only registers. */
	"timer", "psci", "ff300000.power-management",
	/* These look for the number of the chip part, or wait for a reset to end. */
	"ffb00000.usb", "ffaa0000.mmc",
	/* The same for the DMA controller. These need it: display and sound. */
	"ff500000.spi", "ffae0000.i2s", "sound", "audio-codec",
};
#define COUNT ((int)(sizeof(modules) / sizeof(modules[0])))

int main(void)
{
	begin();
	load(modules, COUNT);
	unload(modules, COUNT);
	load(modules, COUNT);
	load(parts, 1);
	/* Long enough for a driver that gives up, and for one that hangs. */
	sleep(12);
	bound(idle, sizeof(idle) / sizeof(idle[0]));
	show("/sys/kernel/debug/devices_deferred");
	show("/proc/interrupts");
	show("/proc/meminfo");
	line("/dev/watchdog", access("/dev/watchdog", 0), access("/dev/watchdog", 0) == 0);
	end();
	return 0;
}
