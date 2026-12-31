// SPDX-License-Identifier: BSD-3-Clause
/*
 * An ST7789V made of software, for panel.c: glass WIDTH HEIGHT FIRST PICTURES SCREEN...
 * It checks the order and the waiting times of the data sheet, and writes what the glass
 * shows at the end, 16 bits for each pixel, the highest first. With "light" in place of a
 * screen it goes on to the light, as the start command does while it loads files. "bar=N" is
 * the bar of the helper for USB with N steps of it bright, drawn in three parts.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "panel.h"

static unsigned long long now;		/* in us */
static unsigned long long reset_at, awake_at;
static int in_reset, was_reset, awake, on, lit, inverted, format, touched;
static unsigned char memory[320][240][2];
static unsigned int x0, x1, y0, y1, x, y, half, got, command, bit_ns;

static void fail(const char *what)
{
	fprintf(stderr, "%s, at %llu us\n", what, now);
	exit(1);
}

static void check(int good, const char *what)
{
	if (!good)
		fail(what);
}

static void begin(unsigned int c)
{
	command = c;
	got = 0;
	switch (c) {
	case 0x11:
		check(now - reset_at >= 120000, "woken too early after the reset");
		check(!awake, "woken twice");
		awake = 1;
		awake_at = now;
		break;
	case 0x21:
		inverted = 1;
		break;
	case 0x29:
		check(awake && now - awake_at >= 120000, "switched on too early");
		on = 1;
		break;
	case 0x2c:
		check(format == 0x05, "a picture without its format");
		x = x0;
		y = y0;
		half = 0;
		break;
	}
}

static void value(unsigned char v)
{
	static unsigned char part[4];

	if (command == 0x2c) {
		check(y <= y1, "more pixels than the area has");
		memory[y][x][half] = v;
		half ^= 1;
		if (!half && x++ == x1) {
			x = x0;
			y++;
		}
		return;
	}
	if (command == 0x3a)
		format = v;
	if (command == 0x36)
		check(v == 0, "the panel turns the picture");
	if (command != 0x2a && command != 0x2b)
		return;
	check(got < 4, "too many values");
	part[got++] = v;
	if (got == 4) {
		unsigned int a = part[0] << 8 | part[1], b = part[2] << 8 | part[3];

		check(a <= b && b < (command == 0x2a ? 240u : 320u), "an area outside");
		if (command == 0x2a)
			x0 = a, x1 = b;
		else
			y0 = a, y1 = b;
	}
}

void panel_send(int data, const unsigned char *bytes, unsigned int n)
{
	static unsigned int spent;

	touched = 1;
	check(was_reset && !in_reset && now - reset_at >= 5000, "a command too early after the reset");
	while (n--) {
		if (data)
			value(*bytes++);
		else
			begin(*bytes++);
		spent += 8 * bit_ns;
	}
	now += spent / 1000;
	spent %= 1000;
}

void panel_reset(int active)
{
	static unsigned long long start;

	touched = 1;
	if (active)
		start = now;
	else
		check(in_reset && now - start >= 10, "too short a reset");
	in_reset = active;
	if (!active) {
		was_reset = 1;
		reset_at = now;
		awake = on = 0;
	}
}

void panel_light(void)
{
	touched = 1;
	check(on, "light on a panel that is off");
	lit = 1;
}

unsigned long panel_ms(void) { return now / 1000; }
void panel_wait_us(unsigned int us) { now += us; }

int main(int argc, char **argv)
{
	struct panel p = { atoi(argv[1]), atoi(argv[2]), atoi(argv[3]) };
	unsigned char *file = malloc(1 << 20);
	unsigned long size;
	int i, answer = 0;
	unsigned int line;
	FILE *f = fopen(argv[4], "rb");

	check(f && argc > 5, "glass WIDTH HEIGHT FIRST PICTURES SCREEN...");
	size = fread(file, 1, 1 << 20, f);
	fclose(f);
	/* So that a read behind the end is found */
	file = realloc(file, size ? size : 1);
	bit_ns = p.height == 240 ? 30 : 50;
	for (i = 5; i < argc; i++) {
		unsigned long long before = now;

		if (!strcmp(argv[i], "light")) {
			panel_go_on(1);
		} else if (!strcmp(argv[i], "later")) {
			/* A file loads, and nobody may wait. */
			panel_go_on(0);
			check(now - before < 100, "waited without need");
			now += 130000;
		} else if (!strncmp(argv[i], "bar=", 4)) {
			unsigned int n = atoi(argv[i] + 4);

			panel_bar(&p, 0, GLUUR_BAR_WIDTH, 0);
			panel_bar(&p, 0, n / 3, 1);
			panel_bar(&p, n / 3, n / 2, 1);
			panel_bar(&p, n / 2, n, 1);
			panel_bar(&p, 5, 5, 1);
			panel_bar(&p, 0, GLUUR_BAR_WIDTH + 1, 1);
			check(n < 3 || (y == y1 + 1 && x == x0), "not the whole bar");
		} else if (panel_show(&p, file, size, argv[i])) {
			answer = 3;
			check(!touched, "a pin was used without a picture");
		} else {
			check(y == y1 + 1 && x == x0 && y0 == p.first && y1 == p.first + p.height - 1 && x1 == p.width - 1, "not the whole picture");
		}
		fprintf(stderr, "%s: %llu us\n", argv[i], now - before);
	}
	fprintf(stderr, "lit %d inverted %d\n", lit, inverted);
	for (line = 0; line < p.height; line++)
		fwrite(memory[p.first + line], 2, p.width, stdout);
	free(file);
	return answer;
}
