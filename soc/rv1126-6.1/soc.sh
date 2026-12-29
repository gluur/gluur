# shellcheck shell=bash disable=SC2034
# SPDX-License-Identifier: BSD-3-Clause
# RV1126B: GL.iNet Comet PoE. See ../README.md for what these names mean.
ARCH=arm64
IMAGE=Image
CROSS_COMPILE=aarch64-linux-gnu-
DTS=arch/arm64/boot/dts/rockchip
DTB_PREFIX=rockchip
BOARDS="rv1126bp-comet-poe"
CHIP_STAGES=
VM_CFLAGS="-march=armv8-a"
