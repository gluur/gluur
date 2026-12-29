// SPDX-License-Identifier: BSD-3-Clause
/*
 * The screens of the boot loaders: two eyes, and one line of text. Every kind of display
 * takes them from here and draws them in its own way.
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
#include "screens.h"

static const struct screen screens[] = {
	{ "starting", 0, 0, "Gluur is starting", "Gluur starts" },
	{ "trial", 1, 0, "Trying the new version", "Trying update" },
	{ "previous", -1, 0, "Back to the old version", "Back to old one" },
	{ "other", 1, 0, "Trying the other version", "Trying other" },
	{ "nothing", SCREEN_CLOSED, 0, "No system found", "No system" },
	{ "hold", 0, 0, "Keep pressing for USB", "Keep pressing" },
	{ "release", 0, 0, "Let go of the button", "Let go now" },
	/* The two texts take turns. */
	{ "drive", 0, 1, "USB drive: SD card", "USB: SD card" },
	{ "drive", 0, 1, "Do not unplug", "Do not unplug" },
};

const struct screen *screen_find(const char *name, unsigned int step)
{
	unsigned int i;

	for (i = 0; name && i < ARRAY_SIZE(screens); i++)
		if (!strcmp(name, screens[i].name))
			return screens[i].stays ? &screens[i + (step & 1)] : &screens[i];
	return 0;
}
