// SPDX-License-Identifier: GPL-2.0-only
/*
 * Temperature sensor of the SG200x, as a thermal zone.
 *
 * Registers and settings: drivers/thermal/cv181x_thermal.c in Sophgo's Linux
 * 5.10, Copyright 2021 CVITEK Inc.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <linux/bitfield.h>
#include <linux/clk.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/thermal.h>

#define TS_CTRL		0x04
#define  CTRL_ENABLE	BIT(0)
#define  CTRL_CHANNELS	GENMASK(7, 4)
#define TS_SET		0x0c
#define  SET_CHOP	GENMASK(5, 4)
#define  SET_SAMPLES	GENMASK(7, 6)
#define  SET_DIVIDER	GENMASK(15, 8)
#define TS_RESULT	0x20
#define  RESULT		GENMASK(12, 0)
#define TS_DDR_CTRL	0x30
#define  DDR_ENABLE	BIT(0)
#define TS_DDR_LIMITS	0x34
#define  DDR_HIGH	GENMASK(12, 0)
#define  DDR_LOW	GENMASK(28, 16)
#define TS_CYCLE	0x64
#define  CYCLE		GENMASK(23, 0)

static int sg200x_thermal_get(struct thermal_zone_device *zone, int *temp)
{
	void __iomem *regs = thermal_zone_device_priv(zone);
	u32 raw = readl(regs + TS_RESULT) & RESULT;

	if (!raw)		/* nothing measured yet */
		return -EAGAIN;
	*temp = (int)((s64)raw * 716000 / 2048) - 273000;
	return 0;
}

static const struct thermal_zone_device_ops sg200x_thermal_ops = {
	.get_temp = sg200x_thermal_get,
};

static void change(void __iomem *reg, u32 mask, u32 value)
{
	writel((readl(reg) & ~mask) | value, reg);
}

static int sg200x_thermal_probe(struct platform_device *pdev)
{
	struct thermal_zone_device *zone;
	struct device *dev = &pdev->dev;
	void __iomem *regs;
	struct clk *clk;

	regs = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(regs))
		return PTR_ERR(regs);
	clk = devm_clk_get_enabled(dev, NULL);
	if (IS_ERR(clk))
		return dev_err_probe(dev, PTR_ERR(clk), "no clock\n");

	/* 25 MHz / 50, 2048 samples, then again after 0x100000 cycles. */
	change(regs + TS_SET, SET_CHOP | SET_SAMPLES | SET_DIVIDER,
	       FIELD_PREP(SET_CHOP, 3) | FIELD_PREP(SET_SAMPLES, 2) |
	       FIELD_PREP(SET_DIVIDER, 49));
	change(regs + TS_CYCLE, CYCLE, 0x100000);
	/* From 85 degrees, and until it is below 75: refresh the memory faster. */
	change(regs + TS_DDR_LIMITS, DDR_HIGH | DDR_LOW,
	       FIELD_PREP(DDR_HIGH, 0x400) | FIELD_PREP(DDR_LOW, 0x3e4));
	change(regs + TS_DDR_CTRL, DDR_ENABLE, DDR_ENABLE);
	change(regs + TS_CTRL, CTRL_CHANNELS | CTRL_ENABLE,
	       FIELD_PREP(CTRL_CHANNELS, 1) | CTRL_ENABLE);

	zone = devm_thermal_of_zone_register(dev, 0, (void __force *)regs,
					     &sg200x_thermal_ops);
	return PTR_ERR_OR_ZERO(zone);
}

static const struct of_device_id sg200x_thermal_match[] = {
	{ .compatible = "gluur,sg200x-thermal" },
	{ }
};

static struct platform_driver sg200x_thermal_driver = {
	.probe = sg200x_thermal_probe,
	.driver = {
		.name = "sg200x-thermal",
		.of_match_table = sg200x_thermal_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(sg200x_thermal_driver);
