// SPDX-License-Identifier: BSD-3-Clause
/*
 * The small display of the NanoKVM Cube and PCIe while the boot loader runs: an SSD1306 at
 * two lines of the chip. This file knows nothing of the chip, see screen.h, so that a test
 * can run it anywhere.
 *
 * The commands and their order are those of crates/tiny-screen in gluur/server, which takes
 * the display over later and sets all of this again.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#ifdef __UBOOT__
#include <common.h>
#else
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#endif
#include "screen.h"
#include "picture.h"

#define COLUMNS PICTURE_WIDTH
#define PAGES PICTURE_PAGES

static u8 shown[PAGES][COLUMNS];

struct panel {
	const char *name;
	u8 address, width, height, first_column;
	u8 mirror_columns, mirror_lines;	/* the commands for it */
};

/* The first series of the board has it at this address too, but at other lines. */
#define ALPHA_ADDRESS 0x3d
/* No board has anything here. Who answers, is no display but a line that stays low. */
#define NOBODY 0x3b

static const struct panel panels[] = {
	{ "cube", 0x3d, 128, 64, 0, 0xa1, 0xc8 },
	/* It shows columns 32 to 95 and pages 0 to 3 this way round, seen on the card. */
	{ "pcie", 0x3c, 64, 32, 32, 0xa0, 0xc0 },
};

/* ---- I2C ---- */

/* Half of a clock. The display allows 400 kHz; this is less than 250 kHz. */
#define HALF_US 2
/* So long may a line need to become high. A display never holds one for long. */
#define RISE_US 50

static int failed;
static int patient;	/* a slow line is not an answer */
static int alpha = -1;	/* not asked yet */

static void let_go(enum screen_line line)
{
	int us;

	screen_pull(line, 0);
	for (us = 0; !failed && !screen_high(line); us++) {
		if (us == RISE_US)
			failed = 1;
		screen_wait_us(1);
	}
}

static void send_byte(u8 b)
{
	int i;

	for (i = 0; i < 8 && !failed; i++, b <<= 1) {
		if (b & 0x80)
			let_go(SCREEN_DATA);
		else
			screen_pull(SCREEN_DATA, 1);
		screen_wait_us(HALF_US);
		let_go(SCREEN_CLOCK);
		screen_wait_us(HALF_US);
		screen_pull(SCREEN_CLOCK, 1);
	}
	/* The display answers with a low line. */
	screen_pull(SCREEN_DATA, 0);
	screen_wait_us(HALF_US);
	let_go(SCREEN_CLOCK);
	screen_wait_us(patient ? RISE_US : HALF_US);
	if (screen_high(SCREEN_DATA))
		failed = 1;
	screen_pull(SCREEN_CLOCK, 1);
}

/* KIND is 0 for commands, 0x40 for a part of the picture, and -1 for the address alone. */
static void transfer(const struct panel *p, int kind, const u8 *bytes, int n)
{
	if (failed)
		return;
	screen_pull(SCREEN_DATA, 1);
	screen_wait_us(HALF_US);
	screen_pull(SCREEN_CLOCK, 1);
	send_byte(p->address << 1);
	if (!failed && kind >= 0)
		send_byte(kind);
	while (n-- > 0 && !failed)
		send_byte(*bytes++);
	/* The end, also after an error: both lines are free again. */
	screen_pull(SCREEN_DATA, 1);
	screen_wait_us(HALF_US);
	screen_pull(SCREEN_CLOCK, 0);
	screen_wait_us(HALF_US);
	screen_pull(SCREEN_DATA, 0);
	screen_wait_us(HALF_US);
}

/* ---- Which display? ---- */

static void reset(void)
{
	screen_pull(SCREEN_CLOCK, 0);
	screen_pull(SCREEN_DATA, 0);
	screen_reset(1);
	screen_wait_us(10);
	screen_reset(0);
	screen_wait_us(100);
}

static int lines_are_free(void)
{
	return screen_high(SCREEN_CLOCK) && screen_high(SCREEN_DATA);
}

/* The address alone, and no command. Both lines have to be free before and after. */
static int answers(u8 address)
{
	const struct panel p = { .address = address };
	int answer;

	if (!lines_are_free())
		return 0;
	failed = 0;
	patient = 1;
	transfer(&p, -1, 0, 0);
	answer = !failed;
	failed = patient = 0;
	screen_wait_us(RISE_US);
	return answer && lines_are_free();
}

int screen_look_alpha(void)
{
	screen_lines(SCREEN_ALPHA);
	reset();
	alpha = answers(ALPHA_ADDRESS) && !answers(NOBODY);
	screen_lines(SCREEN_SHARED);
	return alpha;
}

const char *screen_search(void)
{
	const char *found = "none";
	unsigned int i;

	if (alpha)
		return found;
	reset();
	if (answers(NOBODY))
		return found;
	for (i = 0; i < ARRAY_SIZE(panels); i++)
		if (answers(panels[i].address))
			found = panels[i].name;
	return found;
}

/* ---- The display ---- */

static void begin(const struct panel *p)
{
	const u8 all[] = {
		0xae,		/* off */
		0xa8, 63,	/* lines */
		0xd3, 0,	/* no vertical shift */
		0x40,		/* the first line of the memory is at the top */
		p->mirror_columns, p->mirror_lines,
		0xda, 0x12,	/* neighbouring lines are at opposite sides */
		0xa4, 0xa6,	/* show the memory, 1 is light */
		0x20, 0x02,	/* the column goes on within a page */
		0x8d, 0x14,	/* it makes the voltage for the glass itself */
	};

	reset();
	if (!lines_are_free())
		failed = 1;
	transfer(p, 0, all, sizeof(all));
}

/* Only the pages that changed. FIRST: the memory of the display has noise. */
static void send(const struct panel *p, int first)
{
	int page;

	for (page = 0; page < PAGES && !failed; page++) {
		u8 at[] = { 0xb0 | page, 0, 0x10 };
		u8 line[COLUMNS];

		if (!first && !memcmp(picture[page], shown[page], COLUMNS))
			continue;
		memset(line, 0, sizeof(line));
		memcpy(line + p->first_column, picture[page], p->width);
		transfer(p, 0, at, sizeof(at));
		transfer(p, 0x40, line, sizeof(line));
	}
	memcpy(shown, picture, sizeof(shown));
}

int screen_show(const char *name, const char *what, unsigned int step)
{
	static const struct panel *running;
	const struct panel *p = 0;
	const struct screen *s = screen_find(what, step);
	u8 light[] = { 0x81, 0x7f, 0xaf };
	unsigned int i;

	for (i = 0; name && i < ARRAY_SIZE(panels); i++)
		if (!strcmp(name, panels[i].name))
			p = &panels[i];
	/* Nobody changes the display while the device runs. */
	if (!p || !s || failed || alpha > 0 || (running && running != p))
		return -1;
	picture_draw(p->width, p->height, s, step);
	if (!running)
		begin(p);
	send(p, !running);
	running = p;
	if (s->stays)
		light[1] = 0x10;
	transfer(p, 0, light, sizeof(light));
	return failed ? -1 : 0;
}
