// SPDX-License-Identifier: BSD-3-Clause
/*
 * The first and only program of the virtual machine: looks at what the drivers
 * of the chip made, takes a picture from the HDMI input, has one encoded, and
 * lets the engine encrypt.
 * parts/ plays the chip. This tests that our drivers fit each other and the
 * kernel, not that they fit the chip.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "vm.h"
#include <linux/dma-heap.h>
#include <linux/media-bus-format.h>
#include <linux/rk-mpp.h>
#include <linux/v4l2-subdev.h>
#include <linux/videodev2.h>

static const char *const parts[] = { "gluur-parts" };
static const char *const idle[] = {
	/* starts before there are drivers */
	"timer", "psci",
	/* only registers */
	"80838000.power-management",
};

static void set(const char *name, const char *value)
{
	char p[80];
	int fd;

	snprintf(p, sizeof(p), "/sys/module/gluur_parts/parameters/%s", name);
	fd = open(p, O_WRONLY, 0);
	line(p, write(fd, value, strlen(value)), 1);
	close(fd);
}

static int get(const char *name)
{
	char p[80], b[16] = "";
	int fd;

	snprintf(p, sizeof(p), "/sys/module/gluur_parts/parameters/%s", name);
	fd = open(p, O_RDONLY, 0);
	read(fd, b, sizeof(b) - 1);
	close(fd);
	return atoi(b);
}

/* The device whose name starts so, as /dev/v4l-subdevN or /dev/videoN. */
static int part(const char *name)
{
	for (int i = 0; i < 40; i++) {
		char p[80], b[40] = "";
		int fd;

		snprintf(p, sizeof(p), "/sys/class/video4linux/%s%d/name",
			 i < 20 ? "v4l-subdev" : "video", i % 20);
		fd = open(p, O_RDONLY, 0);
		if (fd < 0)
			continue;
		read(fd, b, sizeof(b) - 1);
		close(fd);
		if (strncmp(b, name, strlen(name)))
			continue;
		snprintf(p, sizeof(p), "/dev/%s%d", i < 20 ? "v4l-subdev" : "video", i % 20);
		return open(p, O_RDWR | O_NONBLOCK, 0);
	}
	line(name, -1, 0);
	return -1;
}

static void format(const char *what, int fd, int pad, int w, int h)
{
	struct v4l2_subdev_format f = {
		.which = V4L2_SUBDEV_FORMAT_ACTIVE, .pad = pad,
		.format = { .width = w, .height = h, .code = MEDIA_BUS_FMT_UYVY8_1X16,
			    .field = V4L2_FIELD_NONE },
	};

	call(what, fd, VIDIOC_SUBDEV_S_FMT, &f);
	line(what, f.format.width, (int)f.format.width == w && (int)f.format.height == h &&
	     f.format.code == MEDIA_BUS_FMT_UYVY8_1X16);
}

static int changed(int fd)
{
	struct v4l2_event e;

	for (int i = 0; i < 30; i++) {
		memset(&e, 0, sizeof(e));
		if (!ioctl(fd, VIDIOC_DQEVENT, &e))
			return e.type == V4L2_EVENT_SOURCE_CHANGE;
		msleep(100);
	}
	return 0;
}

static void picture(int hdmi, int w, int h, u32 mhz100)
{
	int bridge = part("dw-mipi-csi2rx"), cif = part("rkcif-mipi0"), video = part("rkcif-mipi0-id0");
	struct v4l2_dv_timings t = { 0 };
	struct v4l2_format f = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE };
	struct v4l2_requestbuffers r = {
		.count = 4, .type = f.type, .memory = V4L2_MEMORY_MMAP };
	struct v4l2_plane plane[1];
	struct v4l2_buffer b;
	u8 *map[4];
	int type = f.type, last = 0;

	call("what comes in", hdmi, VIDIOC_SUBDEV_QUERY_DV_TIMINGS, &t);
	line("width", t.bt.width, (int)t.bt.width == w);
	line("height", t.bt.height, (int)t.bt.height == h);
	line("clock", t.bt.pixelclock / 10000, t.bt.pixelclock == mhz100 * 10000ull);
	call("set it", hdmi, VIDIOC_SUBDEV_S_DV_TIMINGS, &t);
	format("format of the bridge", bridge, 0, w, h);
	format("format of the camera interface", cif, 0, w, h);

	f.fmt.pix_mp.width = w;
	f.fmt.pix_mp.height = h;
	f.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_UYVY;
	f.fmt.pix_mp.num_planes = 1;
	call("format of the picture", video, VIDIOC_S_FMT, &f);
	line("bytes", f.fmt.pix_mp.plane_fmt[0].sizeimage,
	     (int)f.fmt.pix_mp.plane_fmt[0].sizeimage >= w * h * 2 &&
	     f.fmt.pix_mp.pixelformat == V4L2_PIX_FMT_UYVY);
	call("buffers", video, VIDIOC_REQBUFS, &r);
	for (int i = 0; i < 4; i++) {
		memset(&b, 0, sizeof(b));
		b.type = type;
		b.index = i;
		b.m.planes = plane;
		b.length = 1;
		call("buffer", video, VIDIOC_QUERYBUF, &b);
		map[i] = mmap(NULL, plane[0].length, PROT_READ, MAP_SHARED, video,
			      plane[0].m.mem_offset);
		line("map", i, map[i] != MAP_FAILED);
		call("queue", video, VIDIOC_QBUF, &b);
	}
	call("start", video, VIDIOC_STREAMON, &type);
	for (int i = 0, n = 0; i < 200 && n < 10; i++) {
		u32 first, end;

		memset(&b, 0, sizeof(b));
		b.type = type;
		b.memory = V4L2_MEMORY_MMAP;
		b.m.planes = plane;
		b.length = 1;
		if (ioctl(video, VIDIOC_DQBUF, &b)) {
			msleep(20);
			continue;
		}
		n++;
		memcpy(&first, map[b.index], 4);
		memcpy(&end, map[b.index] + f.fmt.pix_mp.plane_fmt[0].bytesperline * (h - 1) +
		       w * 2 - 4, 4);
		line("picture", first, first == end && (int)first > last);
		last = first;
		ioctl(video, VIDIOC_QBUF, &b);
	}
	line("pictures", last, last > 0);
	call("stop", video, VIDIOC_STREAMOFF, &type);
	r.count = 0;
	for (int i = 0; i < 4; i++)
		munmap(map[i], f.fmt.pix_mp.plane_fmt[0].sizeimage);
	call("no buffers", video, VIDIOC_REQBUFS, &r);
	close(video);
	close(cif);
	close(bridge);
}

static void hdmi(void)
{
	struct v4l2_event_subscription s = { .type = V4L2_EVENT_SOURCE_CHANGE };
	struct v4l2_dv_timings t;
	int fd = part("lt6911c"), r;

	call("events", fd, VIDIOC_SUBSCRIBE_EVENT, &s);
	picture(fd, 1920, 1080, 14850);
	while (changed(fd))
		;
	set("mode", "2");
	line("a new signal is told", 0, changed(fd));
	picture(fd, 1280, 720, 7425);
	set("mode", "0");
	line("no signal is told", 0, changed(fd));
	r = ioctl(fd, VIDIOC_SUBDEV_QUERY_DV_TIMINGS, &t) ? -errno : 0;
	line("no signal", r, r == -ENOLINK);
	close(fd);
}

struct message {
	u32 cmd, flags, size, offset;
	u64 data;
};

/* One job: registers with a file in place of an address, then wait. */
static long job(int fd, int from, int to, u32 *status, u32 *length)
{
	u32 start[8] = { 1 }, pic[0xa4 / 4] = { 0 };
	struct message m[] = {
		{ MPP_CMD_SET_REG_WRITE, MPP_FLAGS_MULTI_MSG, sizeof(start), 0x10, (u64)start },
		{ MPP_CMD_SET_REG_WRITE, MPP_FLAGS_MULTI_MSG, sizeof(pic), 0x270, (u64)pic },
		{ MPP_CMD_SET_REG_READ, MPP_FLAGS_MULTI_MSG, 4, 0x2c, (u64)status },
		{ MPP_CMD_SET_REG_READ, MPP_FLAGS_MULTI_MSG, 4, 0x4000, (u64)length },
		{ MPP_CMD_POLL_HW_FINISH, MPP_FLAGS_MULTI_MSG | MPP_FLAGS_LAST_MSG, 0, 0, 0 },
	};

	pic[(0x280 - 0x270) / 4] = from;
	pic[(0x2b0 - 0x270) / 4] = to;
	pic[(0x310 - 0x270) / 4] = 239 | 134 << 16;
	*status = *length = 0;
	return ioctl(fd, MPP_IOC_CFG_V1, m) ? -errno : 0;
}

static void encode(void)
{
	struct dma_heap_allocation_data a[2];
	u32 type = 16, id = 0, status, length, *in, *out;
	struct message m = { MPP_CMD_QUERY_HW_SUPPORT, 0, 4, 0, (u64)&id };
	int fd = node("/dev/mpp_service"), heap = node("/dev/dma_heap/system"), good;
	long r;

	call("which parts", fd, MPP_IOC_CFG_V1, &m);
	line("the encoder is one of them", id, id >> 16 & 1);
	m.cmd = MPP_CMD_INIT_CLIENT_TYPE;
	m.data = (u64)&type;
	call("take the encoder", fd, MPP_IOC_CFG_V1, &m);
	for (int i = 0; i < 2; i++) {
		memset(&a[i], 0, sizeof(a[i]));
		a[i].len = 1 << 20;
		a[i].fd_flags = O_RDWR;
		call("memory", heap, DMA_HEAP_IOCTL_ALLOC, &a[i]);
	}
	in = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, a[0].fd, 0);
	out = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, a[1].fd, 0);
	for (u32 turn = 1; turn <= 6; turn++) {
		/* The fourth gets no answer. The ones after it must work again. */
		int no = turn == 4;

		if (no || turn == 5)
			set("dead", no ? "1" : "0");
		for (int i = 0; i < 1024; i++)
			in[i] = turn << 16 | i;
		r = job(fd, a[0].fd, a[1].fd, &status, &length);
		good = 1;
		for (int i = 0; i < 1024; i++)
			good &= out[i] == ~in[i];
		say("job %d: %ld, status %x, length %d\n", turn, r, status, length);
		if (no)
			line("no answer is an error", r, !good && !(status & 1));
		else
			line("encoded", r, !r && good && (status & 1) && length == 4096);
	}
	munmap(in, 1 << 20);
	munmap(out, 1 << 20);
	close(a[0].fd);
	close(a[1].fd);
	close(fd);
	close(heap);
}

/* Linux tests each function with known answers when the driver starts. */
static void known_answers(const char *name)
{
	static char list[60000];
	char driver[64], *p = NULL, *end;
	int passed = 0, tries;

	snprintf(driver, sizeof(driver), "driver       : %s\n", name);
	for (tries = 0; tries < 50 && !passed; tries++) {
		int fd = open("/proc/crypto", O_RDONLY, 0);
		long n = 0, r;

		while ((r = read(fd, list + n, sizeof(list) - 1 - n)) > 0)
			n += r;
		close(fd);
		list[n] = 0;
		/* a test that still runs has the same name, and looks like passed */
		p = strstr(list, ": larval") ? NULL : strstr(list, driver);
		end = p ? strstr(p, "\n\n") : NULL;
		if (end)
			*end = 0;
		passed = p && strstr(p, "selftest     : passed");
		if (!passed)
			usleep(100000);
	}
	line(name, tries, passed);
}

/* Ours is in parts/gluur-crypto.c. */
static void encryption(void)
{
	static const char *const modules[] = {
#include "modules.h"
	};
	static const char *const compare[] = { "gluur-crypto" };
	static const char *const timeout[] = { "gluur-crypto dead=1" };
	int crypts, hashes;

	load(modules, sizeof(modules) / sizeof(modules[0]));
	known_answers("ctr-aes-rkce");
	known_answers("gcm-aes-rkce");
	known_answers("sha1-rkce");
	known_answers("sha256-rkce");
	known_answers("hmac-sha1-rkce");
	known_answers("hmac-sha256-rkce");
	/* Linux also says "passed" if it could not test. */
	crypts = get("crypts");
	hashes = get("hashes");
	line("tests of Linux in the engine: encryption", crypts, crypts > 20);
	line("tests of Linux in the engine: hashes", hashes, hashes > 20);

	load(compare, 1);
	crypts = get("crypts") - crypts;
	hashes = get("hashes") - hashes;
	/*
	 * Not all went to the processor. For 8 lengths and 3 keys: 2 turns of
	 * CTR, and 6 of GCM with two steps each. 5 times 8 hashes.
	 */
	line("encrypted by the engine", crypts, crypts >= 8 * 3 * (2 + 6 * 2));
	line("hashes by the engine", hashes, hashes >= 5 * 8);
	unload(compare, 1);

	set("dead", "2");
	load(timeout, 1);
	unload(compare, 1);
	set("dead", "0");
	load(compare, 1);
}

int main(void)
{
	begin();
	load(parts, 1);
	encryption();
	sleep(4);
	bound(idle, sizeof(idle) / sizeof(idle[0]));
	show("/sys/kernel/debug/devices_deferred");
	hdmi();
	encode();
	line("jobs", get("jobs"), get("jobs") == 5);
	line("addresses that lead nowhere", get("lost"), get("lost") == 0);
	line("/dev/watchdog", access("/dev/watchdog", 0), access("/dev/watchdog", 0) == 0);
	show("/proc/interrupts");
	show("/proc/meminfo");
	end();
	return 0;
}
