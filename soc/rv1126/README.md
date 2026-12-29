# RV1126B

Linux 7.3 for the GL.iNet Comet PoE (GL-RM1PE), with an RV1126B-P. See [Kernels](../README.md) for the build, the tests and the folders.

> [!WARNING]
> The Comet is in development. This is tested in a virtual machine only, and no part of it has run on the chip.

Linux 7.3 itself has the clocks, resets, power domains, random numbers and digital audio of this chip. The rest is here. [`rv1126-6.1`](../rv1126-6.1/README.md)
is the same device with Rockchip's own Linux, to compare with.

## What comes from where

| Part | Origin | Licence |
|---|---|---|
| Pins, analog inputs, temperature, Ethernet, USB, camera input | Patches 1 to 7: this chip added to the drivers in Linux, with the numbers from Rockchip's Linux 6.1 | GPL-2.0 |
| PWM | Patch 8: our driver | GPL-2.0 |
| Processor voltage | Patch 9: `regulator-init-microvolt` for `pwm-regulator` | GPL-2.0 |
| HDMI input chip, LT6911C | Patch 10: our driver, with the registers from Rockchip's | GPL-2.0 |
| IOMMU | Patch 11: what the encoder driver needs | GPL-2.0 |
| Encryption | Patch 14: our driver, with the registers from Rockchip's | GPL-2.0 |
| DMA for audio, and the service of the encoder | [Rockchip](sources.conf), at one exact commit, with patches 12 and 13 for this Linux | GPL-2.0 or MIT |
| Device tree | Ours, from the files of Rockchip and GL.iNet | GPL-2.0 or MIT |

## What is different from Rockchip's Linux

- **The encoder runs at 396 MHz, not 480.** The faster clock comes from a source that Linux has no driver for.
- **The processor keeps one speed and one voltage.**
- `CONFIG_HWSPINLOCK_ROCKCHIP` does not exist here. In Rockchip's Linux only the driver of the fuses uses it, and that one is not here either. Two reports say that Rockchip's kernel stops after about 25 seconds without it. We think that this cannot happen here, but nobody has tried.
- The HDMI input is a set of parts, `lt6911c`, `dw-mipi-csi2rx` and `rkcif-mipi0`. A program must set the size in each before it reads from `rkcif-mipi0-id0`. [`tests/vm/init.c`](tests/vm/init.c) shows how.
- The driver of the HDMI chip switches its power and reset. It only reads the chip, apart from the switch that opens its registers.

## Encryption

The chip has an engine for AES (CTR and GCM), SHA-1, SHA-256 and HMAC, and the driver `rkce` for it is a module. It can also do RSA and elliptic curves, which this driver does not use.

Nothing uses the engine by itself: Linux takes the instructions of the processor, which need no waiting for an interrupt. A driver has to ask for it
by name, for example `ctr-aes-rkce`. **Which of the two is faster is not known** before somebody measures it on a device.

Only drivers can use the engine: Linux 7.3 does not give it to programs through `AF_ALG`. For our server it would need a small driver in between.

## Corrected faults

Faults of the original drivers that are corrected here:

- The encoder reported a picture that never got ready as done, with the state of the one before it.
- A program could pass any open file to the encoder driver as one of its own, and one buffer more than there was room for.
- The USB driver in Linux failed on a chip without a clock for the PHY in the device tree.

## Tests for this chip

| Test | What it checks |
|---|---|
| `vm` | Every device gets its driver. A program takes pictures from the HDMI input at two sizes, sees the signal change and stop, and has pictures encoded. The engine encrypts, and must give the same as the processor, also with several requests at the same time. Where the encoder or the engine gives no answer, that is an error, and the next request must work again |

QEMU does not have this chip. Its registers are plain memory there, and two programs of ours play the parts that must answer: [`chip.c`](tests/vm/chip.c)
on a processor of its own while Linux starts, and [`gluur-parts.c`](tests/vm/parts/gluur-parts.c) for the pictures and the encryption. Both follow what the drivers expect. So
the test shows that the drivers fit each other and Linux 7.3. **It cannot show that they fit the chip.**

Not tested at all: sound, data over USB and Ethernet, the eMMC, and every voltage and timing.

## Before the first start on a device

- **Never start this kernel with GL.iNet's system.** That system asks the original driver for the version of the program in the HDMI chip. If the answer is missing, it writes that chip again and again. Others reported this.
- **Take the device tree into the resource part of the start file.** The boot loader reads it from there. Others reported this too.
- **The boot loader also uses this device tree itself.** The nodes have the places and first names that Rockchip's have, but not every property.
- **Voltages** of the processor and the logic are those in GL.iNet's device tree. Nobody measured them with this kernel.
- **The network chip** on the board is not known. The kernel has the drivers of Realtek and Motorcomm.
- The speed of the memory stays as the boot loader set it.
