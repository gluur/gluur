// SPDX-License-Identifier: BSD-3-Clause
/*
 * Runs screen.c of the boot loader against a display made of software. It reads the two
 * lines as an SSD1306 does, and complains about everything that the data sheet forbids.
 *
 *     glass DISPLAY FAULT SCREEN[:STEP]...
 *
 *     glass find BOARD FAULT       BOARD: cube, pcie, alpha or lite
 *
 * The second form looks for the display as the start does, and then shows a screen.
 *
 * It prints what is on the glass after each screen, one line of text for each line of
 * pixels, and then how long it took. The time is that of the waits in screen.c.
 *
 * FAULT: none, absent, clock-low, data-low, or a number: after so many bytes the display
 * does not answer any more. For find also: alpha-low (the lines of the alpha stay low), all
 * (something answers to every address), slow (a line needs 30 us to become high).
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "screen.h"

static struct {
	int pulled[2];		/* by the board */
	int holds;		/* the display pulls the data line */
	int bits, byte, bytes, address, in_transfer, kind, wants;
	unsigned char memory[8][128];
	int page, column, on, mirror_columns, mirror_lines, contrast, resets, in_reset;
} g;
static const char *fault = "none";
static int expected, answers_until = -1, touched, command;
static unsigned long now_us, last_edge, released_us;
static const char *board;	/* only for find */
static enum screen_lines lines;

static void bad(const char *why)
{
	fprintf(stderr, "FAIL: %s, after %d bytes\n", why, g.bytes);
	exit(1);
}

static void order(int b)
{
	if (g.wants) {
		g.wants = 0;
		if (command == 0x81)
			g.contrast = b;
		else if ((command == 0xa8 && b != 63) || (command == 0xd3 && b) || (command == 0xda && b != 0x12) ||
			 (command == 0x20 && b != 2) || (command == 0x8d && b != 0x14))
			bad("wrong value");
		return;
	}
	command = b;
	if (b <= 0x0f)
		g.column = (g.column & 0xf0) | b;
	else if (b <= 0x1f)
		g.column = (g.column & 0x0f) | (b & 7) << 4;
	else if (b >= 0xb0 && b <= 0xb7)
		g.page = b & 7;
	else if (b == 0xae || b == 0xaf)
		g.on = b & 1;
	else if (b == 0xa0 || b == 0xa1)
		g.mirror_columns = b & 1;
	else if (b == 0xc0 || b == 0xc8)
		g.mirror_lines = b == 0xc8;
	else if (b == 0x81 || b == 0xa8 || b == 0xd3 || b == 0xda || b == 0x20 || b == 0x8d)
		g.wants = 1;
	else if (b != 0x40 && b != 0xa4 && b != 0xa6)
		bad("unknown command");
}

static void take(int b)
{
	g.bytes++;
	if (!g.address) {
		if (b != expected << 1 && !board)
			bad("wrong address");
		g.address = b;
		g.kind = -1;
	} else if (g.kind < 0) {
		if (b != 0 && b != 0x40)
			bad("wrong kind");
		g.kind = b;
	} else if (g.kind) {
		g.memory[g.page][g.column++ & 127] = b;
	} else {
		order(b);
	}
}

/* A board of the first series has its display at the other lines. */
static int here(int address)
{
	int alpha = !strcmp(board, "alpha");

	if (!strcmp(fault, "absent") || !g.resets || g.in_reset)
		return 0;
	if (!strcmp(fault, "all"))
		return 1;
	return strcmp(board, "lite") && alpha == (lines == SCREEN_ALPHA) && address == (strcmp(board, "pcie") ? 0x3d : 0x3c);
}

void screen_lines(enum screen_lines which)
{
	if (g.pulled[0] || g.pulled[1] || g.in_transfer)
		bad("a line is still pulled");
	lines = which;
	g.resets = 0;
}

/* The shared data line is the reset button of the computer there. */
static void allowed(void)
{
	if (board && !strcmp(board, "alpha") && lines == SCREEN_SHARED)
		bad("the reset line of the computer was used");
}

static int high(int line)
{
	if (lines == SCREEN_ALPHA && !strcmp(fault, "alpha-low"))
		return 0;
	if (!strcmp(fault, "slow") && line == SCREEN_DATA && now_us - released_us < 30)
		return 0;
	if (!strcmp(fault, line == SCREEN_CLOCK ? "clock-low" : "data-low"))
		return 0;
	return !g.pulled[line] && !(line == SCREEN_DATA && g.holds);
}

void screen_pull(enum screen_line line, int low)
{
	int clock = high(SCREEN_CLOCK), data = high(SCREEN_DATA);

	touched = 1;
	allowed();
	if (line == SCREEN_DATA && g.pulled[line] && !low)
		released_us = now_us;
	if (g.in_reset)
		bad("a line moves during the reset");
	g.pulled[line] = low;
	if (line == SCREEN_DATA && clock && data != high(SCREEN_DATA)) {
		if (now_us - last_edge < 1)
			bad("start or end too early");
		if (data) {
			g.in_transfer = 1;
			g.address = g.bits = g.byte = 0;
		} else if (g.in_transfer) {
			if (g.bits > 1 || g.wants)
				bad("end within a byte or a command");
			g.in_transfer = 0;
		}
	}
	if (line == SCREEN_CLOCK && clock != high(SCREEN_CLOCK)) {
		/* 1.3 us low and 0.6 us high, at least. */
		if (g.in_transfer && now_us - last_edge < (clock ? 1u : 2u))
			bad("too fast");
		last_edge = now_us;
		if (!g.in_transfer)
			return;
		if (!clock) {
			if (g.bits < 8)
				g.byte = g.byte << 1 | high(SCREEN_DATA);
			g.bits++;
		} else if (g.bits == 8) {
			if (board && !g.address && !here(g.byte >> 1)) {
				g.in_transfer = 0;
			} else if (strcmp(fault, "absent") && (answers_until < 0 || g.bytes < answers_until)) {
				take(g.byte);
				g.holds = 1;
			}
		} else if (g.bits == 9) {
			g.bits = g.byte = g.holds = 0;
		}
	}
}

int screen_high(enum screen_line line)
{
	touched = 1;
	allowed();
	return high(line);
}

void screen_reset(int active)
{
	touched = 1;
	allowed();
	if (active) {
		g.resets++;
		g.on = 0;
	} else if (now_us - last_edge < 3) {
		bad("short reset");
	}
	last_edge = now_us;
	g.in_reset = active;
}

void screen_wait_us(unsigned int us)
{
	now_us += us;
}

static void print(int width, int height, int first, int mirrored)
{
	int x, y;

	if (g.mirror_columns != mirrored || g.mirror_lines != mirrored)
		bad("upside down");
	for (y = 0; y < 64; y++)
		for (x = 0; x < 128; x++)
			if ((y >= height || x < first || x >= first + width) && g.memory[y / 8][x] >> (y % 8) & 1)
				bad("light outside of the glass");
	for (y = 0; y < height; y++) {
		for (x = first; x < first + width; x++)
			putchar(g.on && g.memory[y / 8][x] >> (y % 8) & 1 ? '#' : '.');
		putchar('\n');
	}
}

static int find(void)
{
	const char *name;
	int alpha, shown;

	/* Without the first question, nothing is touched. */
	if (strcmp(screen_search(), "none") || touched)
		bad("searched too early");
	alpha = screen_look_alpha();
	printf("alpha %d, %lu us\n", alpha, now_us);
	now_us += 1000000;
	last_edge = now_us;
	name = screen_search();
	printf("display %s, %lu us\n", name, now_us - 1000000);
	expected = strcmp(name, "pcie") ? 0x3d : 0x3c;
	shown = !screen_show(name, "starting", 0);
	/* Also with the wrong name in the settings */
	if (alpha && !screen_show("cube", "starting", 0))
		bad("shown on an alpha board");
	printf("shown %d\n", shown && g.on);
	return 0;
}

int main(int argc, char **argv)
{
	int i, cube, result, all = 0;

	if (argc == 4 && !strcmp(argv[1], "find")) {
		board = argv[2];
		fault = argv[3];
		return find();
	}
	if (argc < 4)
		return 2;
	cube = !strcmp(argv[1], "cube");
	expected = cube ? 0x3d : 0x3c;
	fault = argv[2];
	if (fault[0] >= '0' && fault[0] <= '9')
		answers_until = atoi(fault);
	memset(g.memory, 0xa5, sizeof(g.memory));
	for (i = 3; i < argc; i++) {
		char *step = strchr(argv[i], ':');
		unsigned long before = now_us;

		if (step)
			*step++ = 0;
		result = screen_show(argv[1], argv[i], step ? atoi(step) : 0);
		if (!result) {
			print(cube ? 128 : 64, cube ? 64 : 32, cube ? 0 : 32, cube);
			if (g.in_transfer || g.resets != 1)
				bad("not finished");
		}
		if (g.pulled[0] || g.pulled[1])
			bad("a line is still pulled");
		all |= result;
		printf("%s %s: %s, %lu us, contrast %d, %s\n", argv[1], argv[i], result ? "not shown" : "shown", now_us - before,
		       g.contrast, touched ? "pins used" : "no pin used");
	}
	return all ? 3 : 0;
}
