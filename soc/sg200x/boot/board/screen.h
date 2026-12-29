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

/* What screen.c needs from the board. Each line is pulled low, or let go. */
enum screen_line { SCREEN_CLOCK, SCREEN_DATA };
void screen_pull(enum screen_line line, int low);
int screen_high(enum screen_line line);
void screen_reset(int active);
void screen_wait_us(unsigned int us);

#endif
