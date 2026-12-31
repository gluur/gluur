/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, The Gluur authors */
#ifndef GLUUR_PANEL_H
#define GLUUR_PANEL_H

/* The glass of the board. The picture is turned as the server of Gluur turns it. */
struct panel {
	unsigned int width, height;
	/* Lines in the memory of the panel before the first one on the glass */
	unsigned int first;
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

#ifdef CONFIG_SUPPORT_USBPLUG
/*
 * Only the helper for installing over USB has this: a bar below the text. All of it is dark
 * at first; a part of it, in steps from its left end, becomes bright.
 */
#define GLUUR_BAR_WIDTH 180
#define GLUUR_BAR_HEIGHT 5
#define GLUUR_BAR_TOP 231
void panel_bar(const struct panel *p, unsigned int from, unsigned int to, int bright);

/* From gluur.c, for usb.c: nothing happens without such a board. */
void gluur_picture(const char *board, const char *what);
void gluur_bar(unsigned int from, unsigned int to, int bright);
#endif

/* What panel.c needs from the board. */
void panel_send(int data, const unsigned char *bytes, unsigned int n);
void panel_reset(int active);
void panel_light(void);
unsigned long panel_ms(void);
void panel_wait_us(unsigned int us);

#endif
