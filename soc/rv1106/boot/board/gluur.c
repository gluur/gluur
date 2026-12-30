// SPDX-License-Identifier: BSD-3-Clause
/*
 * The command "gluur" of U-Boot on the RV1106: a picture on the display with colours.
 *
 *     gluur show BOARD SCREEN   a picture, still without light
 *     gluur light [now]         the next step to the light, if it is time for it; or wait for it
 *     gluur failed BOARD        nothing started: the picture for that, and light at once
 *
 * BOARD is the name of a board, or the address of the device tree for Linux, which says
 * which board this is. U-Boot itself is the same for all, and its own tree has one node for
 * each board: gluur-screen.dtsi. Without a node for the board, no pin is touched.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <common.h>
#include <clk.h>
#include <command.h>
#include <dm.h>
#include <dm/device-internal.h>
#include <pwm.h>
#include <asm/gpio.h>
#include <asm/io.h>
#include <linux/libfdt.h>
#include "panel.h"

/* The SPI controller of the chip, only for sending. The names are those of rk_spi.h. */
#define CTRLR0		0x00
#define ENR		0x08
#define SER		0x0c
#define BAUDR		0x10
#define SR		0x24
#define TXDR		0x400
#define SR_BUSY		BIT(0)
#define SR_FULL		BIT(1)
/* 8 bits, the select line stays low, one clock before the first bit, bytes, send only */
#define SEND_BYTES	(1 | 1 << 10 | 1 << 13 | 1 << 18)
#define SPI_CLOCK	200000000

struct screen {
	struct panel panel;
	void *spi;
	struct gpio_desc dc, reset;
	struct udevice *pwm;
	u32 channel, period;
	int dead;
};

static struct screen *screen;

extern const u8 gluur_pictures[], gluur_pictures_end[];
asm(".section .rodata.gluur_pictures, \"a\"\n"
    ".balign 4\n"
    ".global gluur_pictures, gluur_pictures_end\n"
    "gluur_pictures: .incbin \"" GLUUR_PICTURES "\"\n"
    "gluur_pictures_end:\n"
    ".previous\n");

/* A controller that does not go on is left alone: a start never waits for a display. */
static void wait_while(u32 bits)
{
	ulong begin = get_timer(0);

	while (!screen->dead && readl(screen->spi + SR) & bits)
		if (get_timer(begin) > 20)
			screen->dead = 1;
}

void panel_send(int data, const unsigned char *bytes, unsigned int n)
{
	dm_gpio_set_value(&screen->dc, data);
	writel(1, screen->spi + SER);
	while (n-- && !screen->dead) {
		wait_while(SR_FULL);
		writel(*bytes++, screen->spi + TXDR);
	}
	/* The line DC and the select line have to stay until the last bit is out. */
	udelay(1);
	wait_while(SR_BUSY);
	writel(0, screen->spi + SER);
}

void panel_reset(int active)
{
	dm_gpio_set_value(&screen->reset, active);
}

void panel_light(void)
{
	if (screen->dead)
		return;
	/* The longer part of a period is bright, as Linux has it. */
	pwm_set_invert(screen->pwm, screen->channel, false);
	pwm_set_config(screen->pwm, screen->channel, screen->period, screen->period / 4 * 3);
	pwm_set_enable(screen->pwm, screen->channel, true);
}

unsigned long panel_ms(void)
{
	return get_timer(0);
}

void panel_wait_us(unsigned int us)
{
	udelay(us);
}

/* Only now the pins get their functions: U-Boot does that when it starts a device. */
static int gluur_screen_probe(struct udevice *dev)
{
	struct screen *s = dev_get_priv(dev);
	struct ofnode_phandle_args pwm;
	struct clk clock;
	u32 most, divider;
	int e;

	s->spi = dev_read_addr_ptr(dev);
	s->panel.width = dev_read_u32_default(dev, "width", 0);
	s->panel.height = dev_read_u32_default(dev, "height", 0);
	most = dev_read_u32_default(dev, "spi-max-frequency", 0);
	if (!s->spi || !s->panel.width || !s->panel.height || !most)
		return -EINVAL;
	e = clk_get_by_index(dev, 0, &clock);
	if (e)
		return e;
	if ((long)clk_set_rate(&clock, SPI_CLOCK) != SPI_CLOCK)
		return -EIO;
	e = dev_read_phandle_with_args(dev, "pwms", "#pwm-cells", 0, 0, &pwm);
	if (e)
		return e;
	s->channel = pwm.args[0];
	s->period = pwm.args[1];
	e = uclass_get_device_by_ofnode(UCLASS_PWM, pwm.node, &s->pwm);
	if (e)
		return e;
	e = gpio_request_by_name(dev, "dc-gpios", 0, &s->dc, GPIOD_IS_OUT);
	if (!e)
		e = gpio_request_by_name(dev, "reset-gpios", 0, &s->reset, GPIOD_IS_OUT);
	if (e)
		return e;
	/* The divider has to be even. */
	divider = roundup(DIV_ROUND_UP(SPI_CLOCK, most), 2);
	writel(0, s->spi + ENR);
	writel(SEND_BYTES, s->spi + CTRLR0);
	writel(divider, s->spi + BAUDR);
	writel(1, s->spi + ENR);
	return 0;
}

static const struct udevice_id gluur_screen_ids[] = {
	{ .compatible = "gluur,boot-screen" },
	{ }
};

U_BOOT_DRIVER(gluur_screen) = {
	.name = "gluur_screen",
	.id = UCLASS_MISC,
	.of_match = gluur_screen_ids,
	.probe = gluur_screen_probe,
	.priv_auto_alloc_size = sizeof(struct screen),
};

/* The node is gluur-screen-BOARD, or one of the names in "boards" is in the device tree for Linux. */
static int is_for(struct udevice *dev, const char *board)
{
	const char *names = ofnode_get_name(dev->node);
	const void *tree;
	char *end;
	int i, n;

	if (!strncmp(names, "gluur-screen-", 13) && !strcmp(names + 13, board))
		return 1;
	tree = (const void *)simple_strtoul(board, &end, 16);
	if (*end || end == board || !tree || fdt_check_header(tree))
		return 0;

	/* The names of the tree for Linux, one after another */
	names = fdt_getprop(tree, 0, "compatible", &n);
	for (i = 0; names && i < n && !names[n - 1]; i += strlen(names + i) + 1)
		if (dev_read_stringlist_search(dev, "boards", names + i) >= 0)
			return 1;
	return 0;
}

static int find(const char *board)
{
	struct udevice *dev;
	struct uclass *all;

	if (screen)
		return 0;
	if (uclass_get(UCLASS_MISC, &all))
		return -1;
	uclass_foreach_dev(dev, all) {
		if (!device_is_compatible(dev, "gluur,boot-screen") || !is_for(dev, board))
			continue;
		if (device_probe(dev)) {
			puts("gluur: the display does not start\n");
			return -1;
		}
		screen = dev_get_priv(dev);
		return 0;
	}
	return -1;
}

static void show(const char *board, const char *what)
{
	if (!find(board))
		panel_show(&screen->panel, gluur_pictures, gluur_pictures_end - gluur_pictures, what);
}

#ifdef CONFIG_SUPPORT_USBPLUG
/* The helper has nothing else to do, so it waits for the light. */
void gluur_picture(const char *board, const char *what)
{
	show(board, what);
	if (screen)
		panel_go_on(1);
}

void gluur_bar(unsigned int from, unsigned int to, int bright)
{
	if (screen)
		panel_bar(&screen->panel, from, to, bright);
}
#else
/* A start never fails because of a display. */
static int do_gluur(cmd_tbl_t *cmdtp, int flag, int argc, char * const argv[])
{
	if (argc == 4 && !strcmp(argv[1], "show")) {
		show(argv[2], argv[3]);
	} else if ((argc == 2 || (argc == 3 && !strcmp(argv[2], "now"))) && !strcmp(argv[1], "light")) {
		if (screen)
			panel_go_on(argc == 3);
	} else if (argc == 3 && !strcmp(argv[1], "failed")) {
		puts("gluur: nothing starts\n");
		show(argv[2], "nothing");
		if (screen)
			panel_go_on(1);
	} else {
		return CMD_RET_USAGE;
	}
	return CMD_RET_SUCCESS;
}

U_BOOT_CMD(gluur, 4, 0, do_gluur, "picture on the display of the board",
	   "show BOARD SCREEN\n"
	   "gluur light [now]\n"
	   "gluur failed BOARD");
#endif
