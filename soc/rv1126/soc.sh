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
# The driver for encryption gives some work to the first three.
VM_MODULES="sha1 sha256 hmac rkce"
VM_CFLAGS="-march=armv8-a"

# Linux has no driver for the video encoder and the DMA controller of this chip.
# Both come from Rockchip's Linux 6.1, only these files; kernel/patches has what
# they need for ours.
VENDOR_FILES="
	drivers/dma/rockchip-dma.c
	drivers/video/rockchip/mpp/mpp_common.c
	drivers/video/rockchip/mpp/mpp_common.h
	drivers/video/rockchip/mpp/mpp_debug.h
	drivers/video/rockchip/mpp/mpp_iommu.c
	drivers/video/rockchip/mpp/mpp_iommu.h
	drivers/video/rockchip/mpp/mpp_rkvenc2.c
	drivers/video/rockchip/mpp/mpp_service.c
	include/uapi/linux/rk-mpp.h
"
chip_linux() {
	# shellcheck disable=SC2086
	fetch rockchip-linux $VENDOR_FILES
	cp -r "$W/rockchip-linux/." "$W/linux/"
}
