# SPDX-License-Identifier: GPL-2.0-only
obj-m := abi.o
D := $(OSDRV)/interdrv
ccflags-y := -D__CV181X__ -DUSE_KERNEL_MODE \
	-I$(D)/include/common/uapi -I$(D)/include/common/kapi \
	-I$(D)/include/chip/cv181x/uapi -I$(D)/include/chip/cv181x/kapi -I$(D)/vi/chip/cv181x
