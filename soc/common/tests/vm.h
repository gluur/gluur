/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * For the test programs in a virtual machine: they are the first and only
 * program there, and write to the log of the kernel.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "nolibc.h"

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;

static int bad;

/* One write for each line, because every write to /dev/kmsg is a line. */
static __attribute__((format(printf, 1, 2))) void say(const char *f, ...)
{
	char b[512];
	va_list l;
	int n;

	va_start(l, f);
	n = vsnprintf(b, sizeof(b), f, l);
	va_end(l);
	write(1, b, n < (int)sizeof(b) ? n : (int)sizeof(b) - 1);
}

static void line(const char *what, long r, int good)
{
	say("%s %s: %ld (0x%x)\n", good ? "ok  " : "FAIL", what, r, (u32)r);
	if (!good)
		bad++;
}

static inline void put(u8 *b, int at, u32 v)
{
	memcpy(b + at, &v, 4);
}

static inline long call(const char *what, int fd, u32 number, void *arg)
{
	long r = ioctl(fd, number, arg);

	if (r < 0)
		r = -errno;
	line(what, r, r == 0);
	return r;
}

static inline int node(const char *p)
{
	int fd = open(p, O_RDWR, 0);

	line(p, fd < 0 ? -errno : fd, fd >= 0);
	return fd;
}

static inline void show(const char *p)
{
	int fd = open(p, O_RDONLY, 0);
	char b[200];
	int n = 0;

	say("--- %s\n", p);
	while (fd >= 0 && read(fd, b + n, 1) == 1)
		if (b[n++] == '\n' || n == sizeof(b)) {
			write(1, b, n);
			n = 0;
		}
	close(fd);
}

/*
 * Every device of the device tree has its driver. A driver that loads can still
 * refuse its device. idle: the devices that have none here, for a reason.
 */
static inline void bound(const char *const *idle, int count)
{
	DIR *d = opendir("/sys/bus/platform/devices");
	struct dirent e, *r;
	int devices = 0, i;
	char p[200];

	while (d && !readdir_r(d, &e, &r) && r) {
		snprintf(p, sizeof(p), "/sys/bus/platform/devices/%s/of_node", e.d_name);
		/* A syscon is only a set of registers for others. */
		if (e.d_name[0] == '.' || access(p, 0) ||
		    (strlen(e.d_name) > 7 && !strcmp(e.d_name + strlen(e.d_name) - 7, ".syscon")))
			continue;
		devices++;
		snprintf(p, sizeof(p), "/sys/bus/platform/devices/%s/driver", e.d_name);
		for (i = 0; i < count && strcmp(idle[i], e.d_name); i++)
			;
		if (access(p, 0) && i == count) {
			snprintf(p, sizeof(p), "driver for %s", e.d_name);
			line(p, -1, 0);
		}
	}
	line("devices", devices, devices > 0);
	if (d)
		closedir(d);
}

/* An option for a module: "name" or "name option=value". */
static inline void load(const char *const *modules, int count)
{
	for (int i = 0; i < count; i++) {
		const char *o = strchr(modules[i], ' ');
		int n = o ? o - modules[i] : (int)strlen(modules[i]);
		char p[80];
		int fd;
		long r;

		snprintf(p, sizeof(p), "/ko/%.*s.ko", n, modules[i]);
		fd = open(p, O_RDONLY, 0);
		r = fd < 0 ? fd : syscall(__NR_finit_module, fd, o ? o + 1 : "", 0);
		line(modules[i], r < 0 ? -errno : r, r == 0);
		close(fd);
	}
}

static inline void unload(const char *const *modules, int count)
{
	for (int i = count - 1; i >= 0; i--) {
		const char *o = strchr(modules[i], ' ');
		char p[64];
		long r;

		snprintf(p, sizeof(p), "%.*s", o ? (int)(o - modules[i]) : 63, modules[i]);
		for (char *c = p; *c; c++)
			if (*c == '-')
				*c = '_';
		r = syscall(__NR_delete_module, p, O_NONBLOCK);
		line(p, r < 0 ? -errno : r, r == 0);
	}
}

static void begin(void)
{
	mkdir("/proc", 0755);
	mkdir("/sys", 0755);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sys", "/sys", "sysfs", 0, NULL);
	mount("dev", "/dev", "devtmpfs", 0, NULL);
	mount("debug", "/sys/kernel/debug", "debugfs", 0, NULL);
	dup2(open("/dev/kmsg", O_WRONLY, 0), 1);
}

static void end(void)
{
	say("test %s, %d failed\n", bad ? "FAILED" : "passed", bad);
	reboot(LINUX_REBOOT_CMD_POWER_OFF);
}
