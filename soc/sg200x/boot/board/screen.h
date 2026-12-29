/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, The Gluur authors */
#ifndef GLUUR_SCREEN_H
#define GLUUR_SCREEN_H

/*
 * Shows one of the screens. NAME is the display: "cube" or "pcie". With any other name, or
 * none, no pin is touched. The result is 0 if the display took the picture. A display that
 * did not answer once is left alone until the next start.
 *
 * STEP moves the text of a screen that stays for long.
 */
int screen_show(const char *name, const char *what, unsigned int step);

/*
 * Which display is there? The first series of the board, "alpha", has it at other lines,
 * and there the data line of the later boards goes to the reset button of the attached
 * computer. So the lines of the alpha come first, and with an answer there the shared ones
 * are never touched. On the later boards the lines of the alpha go to the Wi-Fi chip, which
 * has to be off for the first question.
 */
int screen_look_alpha(void);		/* 1 if this is an alpha board */
const char *screen_search(void);	/* "cube", "pcie" or "none"; "none" without the first question */

/* What screen.c needs from the board. Each line is pulled low, or let go. */
enum screen_line { SCREEN_CLOCK, SCREEN_DATA };
enum screen_lines { SCREEN_SHARED, SCREEN_ALPHA };
void screen_lines(enum screen_lines which);	/* for all that follow. At the start: shared */
void screen_pull(enum screen_line line, int low);
int screen_high(enum screen_line line);
void screen_reset(int active);
void screen_wait_us(unsigned int us);

#endif
