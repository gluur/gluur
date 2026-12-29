# RV1126B with Linux 6.1

Linux for the GL.iNet Comet PoE (GL-RM1PE), with an RV1126B-P. See [Kernels](../README.md) for the build, the tests and the folders.

> [!WARNING]
> The Comet is in development. This is tested in a virtual machine.

This is Rockchip's Linux 6.1. [`rv1126`](../rv1126/README.md) has the Linux of the other chips, with this chip added by us. This one is for comparison: Rockchip
tested these drivers on the chip, and nobody has tested ours there yet.

## What comes from where

| Part | Origin | Licence |
|---|---|---|
| Linux 6.1 with all drivers of the chip | [Rockchip](sources.conf), at one exact commit | GPL-2.0 |
| Configuration | Rockchip's `rv1126b_defconfig`, with what the Comet needs (`kernel/config`) | GPL-2.0 |
| Device tree | Ours, from the files of Rockchip and GL.iNet | GPL-2.0 or MIT |

## Tests for this chip

| Test | What it checks |
|---|---|
| `vm` | The kernel starts in QEMU and runs programs, and the service of the encoder driver is there |

The virtual machine has nothing of the chip, so its other drivers were built but never started.

## Before the first start on a device

- **Never start this kernel with GL.iNet's system.** That system asks the original driver for the version of the program in the HDMI chip. If the answer is missing, it writes that chip again and again. Others reported this.
- **Take the device tree into the resource part of the start file.** The boot loader reads it from there. Others reported this too.
- **Voltages** of the processor and the logic are those in GL.iNet's device tree. Nobody measured them with this kernel.
- **The HDMI chip** gets its power all the time, because Rockchip's driver does not switch it. Whether it is ready when the driver asks is open. Two other projects had to correct this driver.
- **The network chip** on the board is not known. The kernel has the drivers of Realtek and Motorcomm.
- The speed of the memory stays as the boot loader set it.
- `CONFIG_HWSPINLOCK_ROCKCHIP` must stay on. Without it the chip stops after about 25 seconds, by two reports.
