// SPDX-License-Identifier: BSD-3-Clause
/*
 * Which board is this? The touch panel of a JetKVM is on two lines that a PicoKVM does not
 * use. This asks for it: the address on an I2C bus, made by hand, and nothing more. No line
 * is ever driven high, nothing is read or written, and a line that hangs counts as "no".
 * The chip pulls both lines down a little. So they are high only on a board with resistors
 * for a bus there, and on another one this only looks at them.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include "which.h"

static void put(int line, int high)
{
	which_line(line, high);
	which_wait();
}

/* 1 if a chip answers to this address, 0 if none does, or if this is no working bus. */
static int answers(unsigned int address)
{
	unsigned int bits = address << 1, n, answer;

	put(WHICH_DATA, 1);
	put(WHICH_CLOCK, 1);
	if (!which_is_high(WHICH_DATA) || !which_is_high(WHICH_CLOCK))
		return 0;
	/* The start, 8 bits with the highest first, and the place for the answer */
	put(WHICH_DATA, 0);
	put(WHICH_CLOCK, 0);
	for (n = 0; n < 8; n++) {
		put(WHICH_DATA, bits >> (7 - n) & 1);
		put(WHICH_CLOCK, 1);
		put(WHICH_CLOCK, 0);
	}
	put(WHICH_DATA, 1);
	put(WHICH_CLOCK, 1);
	answer = which_is_high(WHICH_CLOCK) && !which_is_high(WHICH_DATA);
	put(WHICH_CLOCK, 0);
	/* The stop */
	put(WHICH_DATA, 0);
	put(WHICH_CLOCK, 1);
	put(WHICH_DATA, 1);
	return answer && which_is_high(WHICH_DATA);
}

/* The chip answers to its own address, twice, and nobody to one where there is nothing. */
static int is_there(unsigned int address, unsigned int nobody)
{
	return answers(address) && !answers(nobody) && answers(address);
}

int which_has(unsigned int address, unsigned int nobody)
{
	unsigned int ms, n;

	/* Free pins need a moment until they are low. */
	which_wait_ms(5);
	for (n = 0; n < 10; n++) {
		if (!which_is_high(WHICH_DATA) || !which_is_high(WHICH_CLOCK))
			return 0;
		which_wait();
	}
	if (is_there(address, nobody))
		return 1;
	/* A panel can be asleep. After a reset it needs 40 ms. */
	which_reset(1);
	which_wait_ms(10);
	which_reset(0);
	for (ms = 0; ms < 100; ms += 5) {
		which_wait_ms(5);
		if (is_there(address, nobody))
			return 1;
	}
	return 0;
}
