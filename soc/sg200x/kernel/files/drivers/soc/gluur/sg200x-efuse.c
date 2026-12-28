// SPDX-License-Identifier: GPL-2.0-only
/*
 * Reads the eFuses of the SG200x through their shadow registers.
 * There is no way to write: a wrong write cannot be undone.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <linux/clk.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/sg200x.h>

#define SHADOW		0x100
#define SHADOW_SIZE	0x100

static void __iomem *efuse_regs;
static struct clk_bulk_data *efuse_clks;
static int efuse_clk_count;

int sg200x_efuse_read(unsigned int offset, u32 *value)
{
	/* Pairs with the release in probe: the clocks are set before the address. */
	void __iomem *regs = smp_load_acquire(&efuse_regs);
	int ret;

	if (offset >= SHADOW_SIZE || offset & 3)
		return -EINVAL;
	if (!regs)
		return -EPROBE_DEFER;
	ret = clk_bulk_prepare_enable(efuse_clk_count, efuse_clks);
	if (ret)
		return ret;
	*value = readl(regs + SHADOW + offset);
	clk_bulk_disable_unprepare(efuse_clk_count, efuse_clks);
	return 0;
}
EXPORT_SYMBOL_GPL(sg200x_efuse_read);

static int sg200x_efuse_probe(struct platform_device *pdev)
{
	void __iomem *regs = devm_platform_ioremap_resource(pdev, 0);

	if (IS_ERR(regs))
		return PTR_ERR(regs);
	efuse_clk_count = devm_clk_bulk_get_all(&pdev->dev, &efuse_clks);
	if (efuse_clk_count < 0)
		return dev_err_probe(&pdev->dev, efuse_clk_count, "no clocks\n");
	smp_store_release(&efuse_regs, regs);
	return 0;
}

static const struct of_device_id sg200x_efuse_match[] = {
	{ .compatible = "gluur,sg200x-efuse" },
	{ }
};

static struct platform_driver sg200x_efuse_driver = {
	.probe = sg200x_efuse_probe,
	.driver = {
		.name = "sg200x-efuse",
		.of_match_table = sg200x_efuse_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(sg200x_efuse_driver);
