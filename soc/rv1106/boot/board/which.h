/* SPDX-License-Identifier: BSD-3-Clause */
/* Copyright (c) 2026, The Gluur authors */
#ifndef GLUUR_WHICH_H
#define GLUUR_WHICH_H

enum { WHICH_CLOCK, WHICH_DATA };

/* 1 if the chip with this address is there. There is none at NOBODY. */
int which_has(unsigned int address, unsigned int nobody);

/* What which.c needs from the board. "High" lets the line go, so that its resistor pulls it up. */
void which_line(int line, int high);
int which_is_high(int line);
void which_wait(void);
void which_wait_ms(unsigned int ms);
void which_reset(int active);

#endif
