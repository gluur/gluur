// SPDX-License-Identifier: BSD-3-Clause
/*
 * What only the NanoKVM boards need at the start of U-Boot. board.c includes this file.
 *
 * Copyright (c) 2026, The Gluur authors
 *
 * The chip starts with other functions on many of its pins. The programs of the image
 * choose most pins again, but some seconds later: until then no line to the buttons of
 * the attached computer may be anything but an input.
 */
#include "screen.h"

static const struct {
	u16 pin;	/* at 0x03001000 */
	u8 function;
} nanokvm_pins[] = {
	{ 0x038, 3 },	/* GPIOA14: light of the board */
	{ 0x03c, 3 },	/* GPIOA15: clock of the display */
	{ 0x058, 3 },	/* GPIOA27: data of the display */
	{ 0x050, 3 },	/* GPIOA22: reset of the display */
	{ 0x05c, 3 },	/* GPIOA23: power button of the computer */
	{ 0x054, 3 },	/* GPIOA25: reset button of the computer */
	{ 0x060, 3 },	/* GPIOA24: power light of the computer */
	{ 0x04c, 3 },	/* GPIOA26: Wi-Fi on */
	{ 0x064, 6 },	/* UART1: send and receive, the messages of the start */
	{ 0x068, 6 },
	{ 0x070, 2 },	/* UART2: send and receive, for the attached computer */
	{ 0x074, 2 },
	{ 0x090, 5 },	/* I2C4: the HDMI chip */
	{ 0x098, 5 },
	{ 0x18c, 5 },	/* clock for a camera */
	{ 0x0a4, 0 },	/* PWR_GPIO0 */
	{ 0x0ac, 0 },	/* PWR_GPIO2 */
	{ 0x084, 3 },	/* PWR_GPIO3 */
	{ 0x088, 3 },	/* PWR_GPIO4 */
	{ 0x0ec, 3 },	/* GPIOB0 */
};

#define GPIOA		0x03020000
#define GPIOB		0x03021000
#define LEVEL		0x0
#define DIRECTION	0x4
#define LIGHT		BIT(14)
#define WIFI_ON		BIT(26)

/* The timer of U-Boot may not run yet, the counter of the processor does. */
static void nanokvm_wait_ms(unsigned int ms)
{
	u64 end = csr_read(CSR_TIME) + (u64)ms * (SYS_COUNTER_FREQ_IN_SECOND / 1000);

	while (csr_read(CSR_TIME) < end)
		;
}

int cvi_board_init(void)
{
	unsigned int i;

	/* The level first, then the direction, then the pin: no pulse on a line. */
	mmio_clrbits_32(GPIOA + LEVEL, LIGHT | WIFI_ON);
	mmio_setbits_32(GPIOA + DIRECTION, LIGHT | WIFI_ON);
	mmio_setbits_32(GPIOB + LEVEL, BIT(0));
	mmio_setbits_32(GPIOB + DIRECTION, BIT(0));
	for (i = 0; i < ARRAY_SIZE(nanokvm_pins); i++)
		mmio_write_32(PINMUX_BASE + nanokvm_pins[i].pin, nanokvm_pins[i].function);
	/* PWR_GPIO3 and 4 have a second choice, in the part of the chip that is always on. */
	mmio_write_32(0x05027078, 0x11);
	mmio_write_32(0x0502707c, 0x11);

	/* Start the Wi-Fi chip from the beginning, also after a restart. */
	nanokvm_wait_ms(60);
	/* While it is off, its lines are free for this question. */
	screen_look_alpha();
	mmio_setbits_32(GPIOA + LEVEL, WIFI_ON);
	return 0;
}
