// SPDX-License-Identifier: BSD-3-Clause
/*
 * Draws the screens in one colour, for displays with 128x64 and 64x32 pixels.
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
#include "picture.h"
#include "eyes.h"
#include "font.h"

u8 picture[PICTURE_PAGES][PICTURE_WIDTH];

struct line {
	char font;	/* s: small, m: medium */
	const char *text;
};

static void light_up(int x, int y)
{
	if (x >= 0 && x < PICTURE_WIDTH && y >= 0 && y < PICTURE_PAGES * 8)
		picture[y / 8][x] |= 1 << (y % 8);
}

static const char *glyph(char font, char letter)
{
	const char *const *all = font == 'm' ? font_medium : font_small;
	unsigned int c = (u8)letter & 127;

	if (!all[c] && c >= 'a' && c <= 'z')
		c -= 'a' - 'A';
	return all[c] ? all[c] : all['?'];
}

/* Draws one line of text, or only measures it if M is 0. The result is its width. */
static int text(const struct line *l, int x, int y, int m)
{
	const char *t, *g;
	int width = 0, column, row;

	for (t = l->text; *t; t++) {
		column = row = 0;
		for (g = glyph(l->font, *t); *g; g++) {
			if (*g == '/') {
				column = 0;
				row++;
				continue;
			}
			if (m && *g == '#')
				light_up(x + width + column, y + row);
			column++;
		}
		width += column + 1;
	}
	return width - 1;
}

static void stamp(const char *part, int x, int y)
{
	int column = 0;

	for (; *part; part++) {
		if (*part == '/') {
			column = -1;
			y++;
		} else if (*part == '#') {
			light_up(x + column, y);
		}
		column++;
	}
}

static int eyes_width(const struct eye *e)
{
	return 2 * e->width + e->gap;
}

static void eyes(const struct eye *e, int x, int y, int look)
{
	int n, i, j, w = e->pupil_width, h = e->pupil_height, lower = e->width / 15;

	for (n = 0; n < 2; n++, x += e->width + e->gap) {
		stamp(e->rim, x, y + e->rim_top);
		if (look == SCREEN_CLOSED) {
			stamp(e->brow, x, y + e->brow_top + lower);
			stamp(e->lid, x, y + e->lid_top);
			continue;
		}
		stamp(e->brow, x, y + e->brow_top);
		for (j = 0; j < h; j++) {
			for (i = 0; i < w; i++) {
				int dx = 2 * i + 1 - w, dy = 2 * j + 1 - h;

				if (dx * dx * h * h + dy * dy * w * w <= w * w * h * h)
					light_up(x + e->pupil_left + look * 2 * lower + i, y + e->pupil_top + j);
			}
		}
	}
}

/*
 * The USB drive can stay for hours. So the eyes look in from the left and from the right in
 * turn, below the text or above it, and never at quite the same place: no pixel is lit
 * most of the time.
 */
void picture_draw(int width, int height, const struct screen *s, unsigned int step)
{
	int large = height == 64;
	const struct eye *e = large ? &eye_large : &eye_small;
	struct line l = { large ? 'm' : 's', large ? s->large : s->small };
	int side = 0, look = s->look, room, length = text(&l, 0, 0, 0);
	int eyes_y = 0, text_y = large ? 53 : 26;

	memset(picture, 0, sizeof(picture));
	if (s->stays) {
		room = (width - eyes_width(e)) / 2;
		side = room + (int)(step / 2 * 4 % (e->width / 2));
		look = -1;
		if (!(step & 1)) {
			side = -side;
			look = 1;
		}
		if (step / 2 % 5 == 4)
			look = SCREEN_CLOSED;
		if (step & 2) {
			eyes_y = large ? 16 : 8;
			text_y = 1;
		}
	}
	eyes(e, (width - eyes_width(e)) / 2 + side, eyes_y, look);
	/* The text follows as far as it can, and keeps away from the edge. */
	room = (width - length) / 2 - 1;
	side = side > room ? room : side < -room ? -room : side;
	text(&l, (width - length) / 2 + side, text_y, 1);
}
