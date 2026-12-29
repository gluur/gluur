/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, The Gluur authors */
#ifndef GLUUR_PICTURE_H
#define GLUUR_PICTURE_H

#include "screens.h"

/* A byte is a column of 8 pixels, with the top one in the lowest bit, as in an SSD1306. */
#define PICTURE_WIDTH 128
#define PICTURE_PAGES 8
extern unsigned char picture[PICTURE_PAGES][PICTURE_WIDTH];

/* Puts the screen into the top left corner of `picture`. Everything else there is dark. */
void picture_draw(int width, int height, const struct screen *s, unsigned int step);

#endif
