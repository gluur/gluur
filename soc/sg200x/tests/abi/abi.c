// SPDX-License-Identifier: GPL-2.0-only
/*
 * The numbers and the sizes that the Gluur server uses to call the video
 * drivers (crates/board-sg2002/src/layout.rs). This only has to compile.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <linux/kernel.h>
#include <linux/ioctl.h>
#include <linux/types.h>
#include <linux/cvi_base.h>
#include <linux/vb_uapi.h>
#include <linux/cvi_comm_sys.h>
#include <base_ctx.h>
#include <linux/cvi_comm_venc.h>
#include <linux/sys_uapi.h>
#include <linux/vi_uapi.h>
#include <linux/vi_isp.h>
#include <linux/vpss_uapi.h>
#include <linux/cif_uapi.h>
#include <linux/cvi_vc_drv_ioctl.h>

#define NUMBER(name, number) static_assert((name) == (number))
#define SIZE(type, size) static_assert(sizeof(type) == (size))
#define AT(type, member, at) static_assert(offsetof(type, member) == (at))

NUMBER(IOCTL_VB_CMD, 0xc0107308);
SIZE(struct vb_ext_control, 16);
SIZE(struct cvi_vb_pool_cfg, 56);
AT(struct cvi_vb_pool_cfg, pool_name, 9);
AT(struct cvi_vb_pool_cfg, pool_id, 44);
AT(struct cvi_vb_pool_cfg, mem_base, 48);
SIZE(struct cvi_vb_cfg, 904);
NUMBER(VB_IOCTL_SET_CONFIG, 0);
NUMBER(VB_IOCTL_GET_CONFIG, 1);
NUMBER(VB_IOCTL_INIT, 2);
NUMBER(VB_IOCTL_EXIT, 3);
NUMBER(VB_IOCTL_CREATE_POOL, 4);
NUMBER(VB_IOCTL_DESTROY_POOL, 6);

NUMBER(SYS_IOC_G_CTRL, 0xc0085310);
NUMBER(SYS_IOC_S_CTRL, 0xc0085311);
NUMBER(SYS_SET_BINDCFG, 0x40085309);
SIZE(struct sys_ext_control, 16);
SIZE(struct sys_bind_cfg, 420);
AT(struct sys_bind_cfg, mmf_chn_src, 8);
AT(struct sys_bind_cfg, mmf_chn_dst, 20);
NUMBER(SYS_IOCTL_SET_VIVPSSMODE, 0);
NUMBER(SYS_IOCTL_SET_VPSSMODE_EX, 4);
NUMBER(SYS_IOCTL_SET_SYS_INIT, 6);
NUMBER(SYS_IOCTL_GET_SYS_INIT, 7);
NUMBER(CVI_ID_VI, 14);
NUMBER(CVI_ID_VPSS, 6);
NUMBER(CVI_ID_VENC, 7);

NUMBER(VI_IOC_G_CTRL, 0xc0305620);
NUMBER(VI_IOC_S_CTRL, 0xc0305621);
SIZE(struct vi_ext_control, 48);
SIZE(VI_DEV_ATTR_S, 140);
SIZE(VI_PIPE_ATTR_S, 44);
SIZE(VI_CHN_ATTR_S, 44);
SIZE(struct cvi_isp_snr_info, 44);
NUMBER(VI_IOCTL_SDK_CTRL, 48);
NUMBER(VI_SDK_SET_DEV_ATTR, 0);
NUMBER(VI_SDK_ENABLE_DEV, 2);
NUMBER(VI_SDK_CREATE_PIPE, 4);
NUMBER(VI_SDK_START_PIPE, 8);
NUMBER(VI_SDK_SET_CHN_ATTR, 10);
NUMBER(VI_SDK_ENABLE_CHN, 12);
NUMBER(VI_SDK_DISABLE_CHN, 13);

NUMBER(CVI_VPSS_CREATE_GROUP, 0x401c5300);
NUMBER(CVI_VPSS_DESTROY_GROUP, 0x40045301);
NUMBER(CVI_VPSS_START_GROUP, 0x40045303);
NUMBER(CVI_VPSS_STOP_GROUP, 0x40045304);
NUMBER(CVI_VPSS_RESET_GROUP, 0x40045305);
NUMBER(CVI_VPSS_SET_CHN_ATTR, 0x40645321);
NUMBER(CVI_VPSS_ENABLE_CHN, 0x40085323);
NUMBER(CVI_VPSS_DISABLE_CHN, 0x40085324);
NUMBER(CVI_VPSS_ATTACH_VB_POOL, 0x400c5337);
NUMBER(CVI_VPSS_DETACH_VB_POOL, 0x400c5338);

NUMBER(CVI_MIPI_RESET_SENSOR, 0x40046d05);
NUMBER(CVI_MIPI_RESET_MIPI, 0x40046d07);
NUMBER(CVI_MIPI_SET_DEV_ATTR, 0x40c06d01);
NUMBER(CVI_MIPI_ENABLE_SENSOR_CLOCK, 0x40046d10);
NUMBER(CVI_MIPI_UNRESET_SENSOR, 0x40046d06);

NUMBER(CVI_VC_VENC_CREATE_CHN, 0x5600);
NUMBER(CVI_VC_VENC_DESTROY_CHN, 0x5601);
NUMBER(CVI_VC_VENC_RESET_CHN, 0x5602);
NUMBER(CVI_VC_VENC_START_RECV_FRAME, 0x5603);
NUMBER(CVI_VC_VENC_STOP_RECV_FRAME, 0x5604);
NUMBER(CVI_VC_VENC_GET_CHN_ATTR, 0x5607);
NUMBER(CVI_VC_VENC_GET_STREAM, 0x5608);
NUMBER(CVI_VC_VENC_RELEASE_STREAM, 0x5609);
NUMBER(CVI_VC_VENC_REQUEST_IDR, 0x560d);
NUMBER(CVI_VC_VENC_SET_H264_VUI, 0x5614);
NUMBER(CVI_VC_VENC_GET_H264_VUI, 0x5615);
NUMBER(CVI_VC_VENC_GET_RC_PARAM, 0x561a);
NUMBER(CVI_VC_VENC_SET_RC_PARAM, 0x561b);
SIZE(VENC_CHN_ATTR_S, 112);
SIZE(VENC_RECV_PIC_PARAM_S, 4);
AT(VENC_STREAM_S, u32PackCount, 8);
SIZE(VENC_STREAM_S, 384);
SIZE(VENC_PACK_S, 144);
SIZE(CVI_BOOL, 1);
SIZE(VENC_H264_VUI_S, 28);
SIZE(VENC_RC_PARAM_S, 292);
