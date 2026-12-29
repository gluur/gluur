/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, The Gluur authors */
#ifndef GLUUR_SCREENS_H
#define GLUUR_SCREENS_H

#define SCREEN_CLOSED 9

struct screen {
	const char *name;
	signed char look;	/* -1 left, 1 right, or SCREEN_CLOSED: the eyes are shut */
	signed char stays;	/* for hours: it has two texts in turn, and moves */
	const char *large, *small;	/* the text, for displays from 128 and from 64 pixels */
};

/* STEP counts the pictures of a screen that stays. The result is 0 if there is none. */
const struct screen *screen_find(const char *name, unsigned int step);

#endif
