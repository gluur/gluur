// SPDX-License-Identifier: BSD-3-Clause
/* Two lines made of software for which.c, with and without a chip on them, and with faults. */
#include <stdio.h>
#include <stdlib.h>
#include "which.h"

static int ours[2], resistors, chip_low, address, always, stuck[2], got, count, in_word, starts, stops, writes, moved, resets, asleep;
static unsigned int ms, awake_at;

static int level(int line)
{
	if (stuck[line] >= 0)
		return stuck[line];
	return resistors && ours[line] && !(line == WHICH_DATA && chip_low);
}

int which_is_high(int line) { return level(line); }
void which_wait(void) { }
void which_wait_ms(unsigned int n) { ms += n; }

void which_reset(int active)
{
	if (!active) {
		resets++;
		asleep = 0;
		awake_at = ms + 39;
	}
}

/* A chip on I2C as the standard has it: it looks at the edges. */
void which_line(int line, int high)
{
	int clock = level(WHICH_CLOCK), data = level(WHICH_DATA);

	moved = 1;
	ours[line] = high;
	if (clock && level(WHICH_CLOCK) && data != level(WHICH_DATA)) {
		in_word = data;
		starts += data;
		stops += !data;
		got = count = 0;
	} else if (in_word && !clock && level(WHICH_CLOCK)) {
		if (count++ < 8)
			got = got << 1 | level(WHICH_DATA);
		else if (count > 9)
			writes++;
	} else if (in_word && clock && !level(WHICH_CLOCK)) {
		chip_low = count == 8 && (always || (address >= 0 && !asleep && ms >= awake_at && got == address << 1));
	}
}

static void check(const char *what, int chip, int clock, int data, int wanted, int wanted_resets)
{
	int is;

	address = chip;
	stuck[WHICH_CLOCK] = clock;
	stuck[WHICH_DATA] = data;
	ours[0] = ours[1] = 1;
	chip_low = in_word = starts = stops = writes = moved = resets = 0;
	ms = awake_at = 0;
	is = which_has(0x15, 0x2a);
	/* Afterwards the bus is free. The chip got only addresses: the one pulse after each is that of the stop. */
	if (is != wanted || !ours[0] || !ours[1] || chip_low || writes > starts || resets != wanted_resets || (clock < 0 && data < 0 && starts != stops)) {
		printf("FAIL: %s: %d, %d starts, %d stops, %d resets\n", what, is, starts, stops, resets);
		exit(1);
	}
}

int main(void)
{
	resistors = 1;
	check("the chip", 0x15, -1, -1, 1, 0);
	asleep = 1;
	check("the chip is asleep", 0x15, -1, -1, 1, 1);
	if (ms > 60)
		check("too slow", 0, 0, 0, 1, 0);
	check("nothing", -1, -1, -1, 0, 1);
	check("another chip", 0x50, -1, -1, 0, 1);
	check("a chip one place further", 0x16, -1, -1, 0, 1);
	always = 1;
	check("something answers to everything", -1, -1, -1, 0, 1);
	always = 0;
	check("the data line is high", 0x15, -1, 1, 0, 1);
	check("the clock line is high", 0x15, 1, -1, 0, 1);
	/* From here on nothing may be moved. */
	check("the data line is low", 0x15, -1, 0, 0, 0);
	check("the clock line is low", 0x15, 0, -1, 0, 0);
	resistors = 0;
	check("free pins", -1, -1, -1, 0, 0);
	if (moved) {
		puts("FAIL: free pins were driven");
		return 1;
	}
	puts("the board is known by its touch panel, and only by that one");
	return 0;
}
