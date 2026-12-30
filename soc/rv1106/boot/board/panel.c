// SPDX-License-Identifier: BSD-3-Clause
/*
 * The display with colours of the JetKVM and the PicoKVM while the boot loader runs: an
 * ST7789V. This file knows nothing of the chip, see panel.h, so that a test can run it
 * anywhere. The settings are those of soc/rv1106/firmware/make-st7789v.py, for Linux.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#ifdef __UBOOT__
#include <common.h>
#else
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
#endif
#include "panel.h"

#define EXIT_SLEEP 0x11
#define ON 0x29
#define COLUMNS 0x2a
#define LINES 0x2b
#define WRITE 0x2c

#define PIXELS (300 * 240)
#define SETTLE_MS 120

/* The number of values, the command, and the values. */
static const u8 settings[] = {
	1, 0x36, 0x00,		/* nothing turned, red first */
	1, 0x3a, 0x05,		/* 16 bits per pixel */
	5, 0xb2, 0x05, 0x05, 0x00, 0x33, 0x33,
	1, 0xb7, 0x75,
	2, 0xc2, 0x01, 0xff,
	1, 0xc3, 0x13,
	1, 0xc4, 0x20,
	1, 0xbb, 0x22,
	1, 0xc5, 0x20,
	2, 0xd0, 0xa4, 0xa1,
	14, 0xe0, 0xd0, 0x05, 0x0a, 0x09, 0x08, 0x05, 0x2e, 0x44, 0x45, 0x0f, 0x17, 0x16, 0x2b, 0x33,
	14, 0xe1, 0xd0, 0x05, 0x0a, 0x09, 0x08, 0x05, 0x2e, 0x43, 0x45, 0x0f, 0x16, 0x16, 0x2b, 0x33,
	0, 0x21,		/* this glass shows everything inverted without it */
};

static enum { UNTOUCHED, ASLEEP, WAKING, LIT } state;
static unsigned long since;
static u16 pixels[PIXELS];

static unsigned int half(const u8 *p)
{
	return p[0] | p[1] << 8;
}

static unsigned int whole(const u8 *p)
{
	return half(p) | half(p + 2) << 16;
}

/* The picture WHAT, turned for the glass, into PIXELS. Nothing in the file is trusted. */
static int unpack(const struct panel *p, const u8 *file, unsigned long size, const char *what)
{
	unsigned int turned = p->width != p->height;
	unsigned int width = turned ? p->height : p->width, height = turned ? p->width : p->height;
	unsigned long at = 12, left;
	const u8 *head, *run;
	unsigned int count, n, i, length, color, x, y;

	if (width * height > PIXELS || size < at || memcmp(file, "GLUURPIC", 8))
		return -1;
	for (count = whole(file + 8); count; count--, at += 20 + length) {
		if (size - at < 20)
			return -1;
		head = file + at;
		length = whole(head + 16);
		if (length > size - at - 20)
			return -1;
		if (head[11] || strcmp((const char *)head, what) || half(head + 12) != width || half(head + 14) != height)
			continue;
		left = length;
		for (run = head + 20, n = 0; n < width * height; run += 3, left -= 3) {
			if (left < 3 || run[2] + 1u > width * height - n)
				return -1;
			color = half(run);
			for (i = 0; i <= run[2]; i++, n++) {
				x = n % width;
				y = n / width;
				/* A quarter turn, or upside down */
				if (turned)
					pixels[x * p->width + p->width - 1 - y] = color;
				else
					pixels[width * height - 1 - n] = color;
			}
		}
		return 0;
	}
	return -1;
}

static void command(u8 c, const u8 *values, unsigned int n)
{
	panel_send(0, &c, 1);
	if (n)
		panel_send(1, values, n);
}

static void area(u8 c, unsigned int size)
{
	u8 v[] = { 0, 0, (size - 1) >> 8, (size - 1) & 255 };

	command(c, v, sizeof(v));
}

int panel_show(const struct panel *p, const void *file, unsigned long size, const char *what)
{
	unsigned int i, n;
	u8 line[2 * 240];

	if (p->width > 240 || unpack(p, file, size, what))
		return -1;
	if (state == UNTOUCHED) {
		panel_reset(1);
		panel_wait_us(20);
		panel_reset(0);
		since = panel_ms();
		panel_wait_us(5000);
		for (i = 0; i < sizeof(settings); i += settings[i] + 2)
			command(settings[i + 1], settings + i + 2, settings[i]);
		state = ASLEEP;
	}
	area(COLUMNS, p->width);
	area(LINES, p->height);
	command(WRITE, 0, 0);
	for (i = 0; i < p->width * p->height; i += p->width) {
		for (n = 0; n < p->width; n++) {
			line[2 * n] = pixels[i + n] >> 8;
			line[2 * n + 1] = pixels[i + n];
		}
		panel_send(1, line, 2 * p->width);
	}
	return 0;
}

#ifdef CONFIG_SUPPORT_USBPLUG
/* The yellow of the picture, and a grey */
#define BRIGHT 0xfe66
#define DARK 0x4208

static void part(u8 c, unsigned int first, unsigned int size)
{
	unsigned int last = first + size - 1;
	u8 v[] = { first >> 8, first & 255, last >> 8, last & 255 };

	command(c, v, sizeof(v));
}

void panel_bar(const struct panel *p, unsigned int from, unsigned int to, int bright)
{
	unsigned int turned = p->width != p->height, x, n;
	unsigned int width = turned ? p->height : p->width, color = bright ? BRIGHT : DARK;
	u8 line[2 * GLUUR_BAR_WIDTH];

	if (state == UNTOUCHED || from >= to || to > GLUUR_BAR_WIDTH)
		return;
	for (n = 0; n < sizeof(line); n += 2) {
		line[n] = color >> 8;
		line[n + 1] = color & 255;
	}
	x = (width - GLUUR_BAR_WIDTH) / 2 + from;
	n = to - from;
	/* Turned as unpack() turns the picture */
	if (turned) {
		part(COLUMNS, p->width - GLUUR_BAR_TOP - GLUUR_BAR_HEIGHT, GLUUR_BAR_HEIGHT);
		part(LINES, x, n);
	} else {
		part(COLUMNS, p->width - x - n, n);
		part(LINES, p->height - GLUUR_BAR_TOP - GLUUR_BAR_HEIGHT, GLUUR_BAR_HEIGHT);
	}
	command(WRITE, 0, 0);
	for (x = 0; x < GLUUR_BAR_HEIGHT; x++)
		panel_send(1, line, 2 * n);
}
#endif

/* A panel that was on before the restart needs the time after its reset, too. */
void panel_go_on(int now)
{
	while (state == ASLEEP || state == WAKING) {
		while (panel_ms() - since <= SETTLE_MS) {
			if (!now)
				return;
			panel_wait_us(1000);
		}
		if (state == ASLEEP) {
			command(EXIT_SLEEP, 0, 0);
			since = panel_ms();
			state = WAKING;
		} else {
			command(ON, 0, 0);
			panel_light();
			state = LIT;
		}
	}
}
