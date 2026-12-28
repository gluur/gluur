// SPDX-License-Identifier: BSD-3-Clause
/*
 * The first and only program of the virtual machine: loads the drivers, and
 * calls them in the order of the Gluur server, up to a running video input.
 * The registers are plain memory there, so no picture comes. This tests that
 * the drivers start, take the calls and can be removed.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "vm.h"

static const char *const modules[] = {
	"vm_registers", "soph_sys", "soph_base", "soph_mipi_rx lt_int=1", "soph_vi", "soph_vpss",
	"soph_vcodec", "soph_jpeg", "soph_vc_driver MaxVencChnNum=9 MaxVdecChnNum=9",
	"nk_srtp",
#include "modules.h"
};
#define COUNT ((int)(sizeof(modules) / sizeof(modules[0])))

/* A number, and a value or an address. */
static long command(const char *what, int fd, u32 number, u32 id, u64 value)
{
	u8 b[16] = { 0 };

	put(b, 0, id);
	memcpy(b + 8, &value, 8);
	return call(what, fd, number, b);
}

static long input(const char *what, int fd, u32 id, int dev, int pipe, int chn, void *data)
{
	u8 b[48] = { 0 };

	put(b, 0, 48);
	put(b, 4, id);
	put(b, 8, dev);
	put(b, 12, pipe);
	put(b, 16, chn);
	memcpy(b + 24, &data, 8);
	return call(what, fd, 0xc0305621, b);
}

#define W 1920
#define H 1080

static void video(void)
{
	int base = node("/dev/cvi-base"), sys = node("/dev/cvi-sys");
	int vi = node("/dev/cvi-vi"), vpss = node("/dev/cvi-vpss");
	int mipi = node("/dev/cvi-mipi-rx"), enc = node("/dev/cvi_vc_enc0");
	static u8 pools[904], bind[420];
	u8 b[192];
	u32 pool;
	long r;

	put(pools, 0, 1);
	put(pools, 8, 4177920);
	put(pools, 12, 2);
	pools[16] = 2;
	memcpy(pools + 17, "gluur_input", 11);
	command("pools: set", base, 0xc0107308, 0, (u64)pools);
	command("pools: get", base, 0xc0107308, 1, (u64)pools);
	line("pools: count", pools[0], pools[0] == 1);
	command("pools: init", base, 0xc0107308, 2, 0);

	memset(b, 0, sizeof(b));
	command("system: ready?", sys, 0xc0085310, 7, 0);
	command("system: input mode", sys, 0xc0085311, 0, (u64)b);
	command("system: scaler mode", sys, 0xc0085311, 4, (u64)b);
	command("system: ready", sys, 0xc0085311, 6, 1);

	put(b, 4, W); put(b, 8, H); put(b, 12, 23); put(b, 16, -1); put(b, 20, -1);
	call("scaler: create", vpss, 0x401c5300, b);
	memset(b, 0, sizeof(b));
	call("scaler: reset", vpss, 0x40045305, b);
	call("scaler: start", vpss, 0x40045303, b);
	bind[0] = 1;
	put(bind, 8, 14);
	put(bind, 20, 6);
	call("bind input", sys, 0x40085309, bind);

	put(b, 0, 8); put(b, 8, 1);
	for (int i = 12; i < 28; i += 4)
		put(b, i, -1);
	put(b, 28, 2); put(b, 32, 1); put(b, 36, 1); put(b, 48, 1);
	put(b, 60, W); put(b, 72, H); put(b, 96, W); put(b, 100, H);
	put(b, 108, H); put(b, 124, 60);
	input("input: device", vi, 0, 0, -1, -1, b);
	input("input: enable device", vi, 2, 0, -1, -1, NULL);

	memset(b, 0, sizeof(b));
	call("receiver: hold source", mipi, 0x40046d05, b);
	call("receiver: hold", mipi, 0x40046d07, b);
	put(b, 4, 4); put(b, 16, 3);
	b[20] = 2; b[22] = 4; b[24] = 3; b[26] = 1; b[45] = 1; b[46] = 8;
	call("receiver: settings", mipi, 0x40c06d01, b);
	memset(b, 0, sizeof(b));
	call("receiver: clock", mipi, 0x40046d10, b);
	call("receiver: release source", mipi, 0x40046d06, b);

	put(b, 8, W); put(b, 12, H); put(b, 16, 9); put(b, 20, 1); put(b, 24, 2);
	put(b, 28, 1); put(b, 32, -1); put(b, 36, -1); put(b, 40, 1);
	input("input: pipe", vi, 4, -1, 0, -1, b);
	input("input: start pipe", vi, 8, -1, 0, -1, NULL);
	{
		u8 c[48] = { 0 }, s[44] = { 0 };
		unsigned short v[8] = { W, H, 0, 0, W, H, W, H };
		void *p = s;

		put(s, 8, 1);
		memcpy(s + 12, v, 16);
		put(c, 0, 20);
		memcpy(c + 40, &p, 8);
		call("input: source", vi, 0xc0305621, c);
	}
	memset(b, 0, sizeof(b));
	put(b, 0, W); put(b, 4, H); put(b, 8, 19); put(b, 20, 1);
	put(b, 32, -1); put(b, 36, -1); put(b, 40, -1);
	input("input: channel", vi, 10, -1, 0, 0, b);
	memset(b, 0, sizeof(b));
	put(b, 0, 40);
	call("input: buffer size", vi, 0xc0305620, b);
	input("input: enable channel", vi, 12, -1, 0, 0, NULL);

	memset(b, 0, sizeof(b));
	put(b, 0, 3133440); put(b, 4, 2); b[8] = 2; memcpy(b + 9, "gluur_h264", 10);
	command("pools: create", base, 0xc0107308, 4, (u64)b);
	memcpy(&pool, b + 44, 4);

	/* As the server fills the end of a block, through /dev/mem. */
	{
		int mem = open("/dev/mem", O_RDWR | O_SYNC, 0);
		u64 at;
		u8 *m;

		memcpy(&at, b + 48, 8);
		m = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, mem, at);
		line("/dev/mem", (long)m, m != MAP_FAILED);
		if (m != MAP_FAILED) {
			memset(m, 0x80, 4096);
			line("/dev/mem: data", m[4095], m[4095] == 0x80);
			munmap(m, 4096);
		}
		close(mem);
	}

	memset(b, 0, sizeof(b));
	put(b, 8, W); put(b, 12, H); put(b, 20, 19); put(b, 24, 60); put(b, 28, 30);
	call("scaler: output", vpss, 0x40645321, b);
	memset(b, 0, sizeof(b));
	put(b, 8, pool);
	call("scaler: attach", vpss, 0x400c5337, b);
	memset(b, 0, sizeof(b));
	call("scaler: enable", vpss, 0x40085323, b);
	/* No encoder yet: the driver has its own code for that. */
	r = ioctl(enc, 0x5607, b);
	if (r == -1)
		r = -errno;
	line("encoder: settings", r, (u32)r == 0xc0078005);
	sleep(1);
	show("/proc/cvitek/vb");
	show("/proc/cvitek/vi_dbg");
	show("/sys/kernel/debug/sg200x-vmem");
	show("/proc/interrupts");

	memset(b, 0, sizeof(b));
	call("scaler: disable", vpss, 0x40085324, b);
	put(b, 8, pool);
	call("scaler: detach", vpss, 0x400c5338, b);
	bind[0] = 0;
	call("unbind input", sys, 0x40085309, bind);
	input("input: disable channel", vi, 13, -1, 0, 0, NULL);
	memset(b, 0, sizeof(b));
	call("scaler: stop", vpss, 0x40045304, b);
	call("scaler: destroy", vpss, 0x40045301, b);
	command("pools: destroy", base, 0xc0107308, 6, pool);
	command("pools: exit", base, 0xc0107308, 3, 0);
	close(enc); close(mipi); close(vpss); close(vi); close(sys); close(base);
}

/* The interrupts of the scaler that wait. Plain memory here: a clear does not work. */
static void waiting(u32 status)
{
	int mem = open("/dev/mem", O_RDWR | O_SYNC, 0);
	volatile u32 *top = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, mem, 0x9a080000);

	if ((long)top > 0) {
		top[0x34 / 4] = status;
		munmap((void *)top, 4096);
	}
	close(mem);
}

static const char *const idle[] = {
	/* Parts of the virtual machine, and one that OpenSBI uses. */
	"poweroff", "reboot", "100000.test", "10000000.serial", "2000000.clint",
};

int main(void)
{
	begin();
	load(modules, COUNT);
	video();
	/* A second time: everything was given back. */
	video();
	unload(modules, COUNT);
	show("/sys/kernel/debug/sg200x-vmem");
	line("nk-srtp gone", access("/dev/nk-srtp", 0), access("/dev/nk-srtp", 0) < 0);
	/* An interrupt that cannot be cleared: no scaler, but Linux goes on. */
	waiting(3);
	load(modules, 6);
	line("no scaler", access("/dev/cvi-vpss", 0), access("/dev/cvi-vpss", 0) < 0);
	unload(modules, 6);
	waiting(0);
	load(modules, COUNT);
	bound(idle, sizeof(idle) / sizeof(idle[0]));
	show("/proc/meminfo");
	end();
	return 0;
}
