/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, The Gluur authors */
#ifndef GLUUR_PANEL_H
#define GLUUR_PANEL_H

/* The glass of the board. The picture is turned as the server of Gluur turns it. */
struct panel {
	unsigned int width, height;
};

/*
 * Puts a picture of FILE into the memory of the panel, and starts it if that was not done.
 * FILE has the form that boot_pictures of gluur/server writes. The panel stays dark. The
 * result is 0, or -1 without such a picture; then no pin is touched.
 */
int panel_show(const struct panel *p, const void *file, unsigned long size, const char *what);

/*
 * The next steps up to the light. The panel needs twice 120 ms for them, and the caller has
 * other work to do then: so this returns at once if it is too early. With NOW it waits.
 */
void panel_go_on(int now);

/* What panel.c needs from the board. */
void panel_send(int data, const unsigned char *bytes, unsigned int n);
void panel_reset(int active);
void panel_light(void);
unsigned long panel_ms(void);
void panel_wait_us(unsigned int us);

#endif
