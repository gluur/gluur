// SPDX-License-Identifier: GPL-2.0
/*
 * An HDMI input in three parts, for tests in a virtual machine: a receiver that knows the timings of the signal, a bridge, and a device
 * that writes pictures into memory. It is as strict as the real ones: nothing starts before all parts agree on the format.
 *
 * Parameters: mode (0: no signal, 1: 1280x720 at 60, 2: 640x480 at 60), can be written at any time.
 *             linked (0: the link to the video device is switched off at the start)
 */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/v4l2-dv-timings.h>
#include <linux/workqueue.h>
#include <media/media-device.h>
#include <media/v4l2-device.h>
#include <media/v4l2-dv-timings.h>
#include <media/v4l2-event.h>
#include <media/v4l2-ioctl.h>
#include <media/v4l2-subdev.h>
#include <media/videobuf2-v4l2.h>
#include <media/videobuf2-vmalloc.h>

static const struct v4l2_dv_timings signals[] = {
	{},
	V4L2_DV_BT_CEA_1280X720P60,
	V4L2_DV_BT_DMT_640X480P60,
};

static const struct v4l2_dv_timings_cap limits = {
	.type = V4L2_DV_BT_656_1120,
	.reserved = { 0 },
	V4L2_INIT_BT_TIMINGS(640, 1920, 350, 1200, 13000000, 165000000, V4L2_DV_BT_STD_CEA861 | V4L2_DV_BT_STD_DMT,
			     V4L2_DV_BT_CAP_PROGRESSIVE)
};

struct part {
	struct v4l2_subdev sd;
	struct media_pad pads[2];
	struct v4l2_mbus_framefmt fmt;
	bool on;
};

struct buffer {
	struct vb2_v4l2_buffer vb;
	struct list_head list;
};

static struct device_state {
	struct device *dev;
	struct media_device mdev;
	struct v4l2_device v4l2;
	struct part receiver, bridge;
	struct v4l2_dv_timings timings;
	u8 edid[256];
	unsigned int blocks;
	struct video_device vdev;
	struct media_pad pad;
	struct media_pipeline pipe;
	struct vb2_queue queue;
	struct mutex lock;
	spinlock_t list_lock;
	struct list_head list;
	struct v4l2_pix_format_mplane pix;
	struct delayed_work work;
	unsigned int count;
	bool ready;
} st;

static int mode = 1;
static bool linked = true;
module_param(linked, bool, 0444);

static int set_mode(const char *text, const struct kernel_param *p)
{
	static const struct v4l2_event ev = {
		.type = V4L2_EVENT_SOURCE_CHANGE,
		.u.src_change.changes = V4L2_EVENT_SRC_CH_RESOLUTION,
	};
	int n, r = kstrtoint(text, 0, &n);

	if (r)
		return r;
	if (n < 0 || n >= ARRAY_SIZE(signals))
		return -EINVAL;
	mode = n;
	if (st.ready)
		v4l2_subdev_notify_event(&st.receiver.sd, &ev);
	return 0;
}

static const struct kernel_param_ops mode_ops = { .set = set_mode, .get = param_get_int };
module_param_cb(mode, &mode_ops, &mode, 0644);

static bool known(u32 code)
{
	return code == MEDIA_BUS_FMT_UYVY8_1X16;
}

/* ---- the receiver ---- */

static int r_query(struct v4l2_subdev *sd, unsigned int pad, struct v4l2_dv_timings *t)
{
	if (pad)
		return -EINVAL;
	if (!mode)
		return -ENOLINK;
	*t = signals[mode];
	return 0;
}

static int r_set_timings(struct v4l2_subdev *sd, unsigned int pad, struct v4l2_dv_timings *t)
{
	if (pad)
		return -EINVAL;
	if (st.receiver.on)
		return -EBUSY;
	if (!v4l2_valid_dv_timings(t, &limits, NULL, NULL))
		return -ERANGE;
	st.timings = *t;
	return 0;
}

static int r_get_timings(struct v4l2_subdev *sd, unsigned int pad, struct v4l2_dv_timings *t)
{
	*t = st.timings;
	return 0;
}

static int r_limits(struct v4l2_subdev *sd, struct v4l2_dv_timings_cap *cap)
{
	if (cap->pad)
		return -EINVAL;
	*cap = limits;
	return 0;
}

static int r_get(struct v4l2_subdev *sd, struct v4l2_subdev_state *state, struct v4l2_subdev_format *f)
{
	f->format = st.receiver.fmt;
	f->format.width = st.timings.bt.width;
	f->format.height = st.timings.bt.height;
	f->format.field = V4L2_FIELD_NONE;
	f->format.colorspace = V4L2_COLORSPACE_SMPTE170M;
	return 0;
}

static int r_set(struct v4l2_subdev *sd, struct v4l2_subdev_state *state,
		 struct v4l2_subdev_format *f)
{
	if (st.receiver.on)
		return -EBUSY;
	if (known(f->format.code) && f->which == V4L2_SUBDEV_FORMAT_ACTIVE)
		st.receiver.fmt.code = f->format.code;
	return r_get(sd, state, f);
}

static int r_get_edid(struct v4l2_subdev *sd, struct v4l2_subdev_edid *e)
{
	if (e->pad)
		return -EINVAL;
	if (!st.blocks)
		return -ENODATA;
	if (e->start_block >= st.blocks)
		return -EINVAL;
	e->blocks = min(e->blocks, st.blocks - e->start_block);
	memcpy(e->edid, st.edid + 128 * e->start_block, 128 * e->blocks);
	return 0;
}

static int r_set_edid(struct v4l2_subdev *sd, struct v4l2_subdev_edid *e)
{
	if (e->pad || e->start_block)
		return -EINVAL;
	if (e->blocks > 2) {
		e->blocks = 2;
		return -E2BIG;
	}
	memcpy(st.edid, e->edid, 128 * e->blocks);
	st.blocks = e->blocks;
	dev_info(st.dev, "EDID of %u blocks\n", e->blocks);
	return 0;
}

static int r_subscribe(struct v4l2_subdev *sd, struct v4l2_fh *fh, struct v4l2_event_subscription *sub)
{
	if (sub->type != V4L2_EVENT_SOURCE_CHANGE)
		return -EINVAL;
	return v4l2_src_change_event_subdev_subscribe(sd, fh, sub);
}

static int s_stream(struct v4l2_subdev *sd, int on)
{
	container_of(sd, struct part, sd)->on = on;
	return 0;
}

static const struct v4l2_subdev_core_ops r_core = {
	.subscribe_event = r_subscribe,
	.unsubscribe_event = v4l2_event_subdev_unsubscribe,
};
static const struct v4l2_subdev_video_ops p_video = { .s_stream = s_stream };
static const struct v4l2_subdev_pad_ops r_pad = {
	.get_fmt = r_get,
	.set_fmt = r_set,
	.get_edid = r_get_edid,
	.set_edid = r_set_edid,
	.s_dv_timings = r_set_timings,
	.g_dv_timings = r_get_timings,
	.query_dv_timings = r_query,
	.dv_timings_cap = r_limits,
};
static const struct v4l2_subdev_ops r_ops = { .core = &r_core, .video = &p_video, .pad = &r_pad };

/* ---- the bridge: what goes in at pad 0 comes out at pad 1 ---- */

static int b_get(struct v4l2_subdev *sd, struct v4l2_subdev_state *state, struct v4l2_subdev_format *f)
{
	f->format = st.bridge.fmt;
	return 0;
}

static int b_set(struct v4l2_subdev *sd, struct v4l2_subdev_state *state,
		 struct v4l2_subdev_format *f)
{
	if (st.bridge.on)
		return -EBUSY;
	if (f->pad == 0 && f->which == V4L2_SUBDEV_FORMAT_ACTIVE) {
		if (!known(f->format.code))
			f->format.code = MEDIA_BUS_FMT_UYVY8_1X16;
		st.bridge.fmt = f->format;
	}
	return b_get(sd, state, f);
}

static const struct v4l2_subdev_pad_ops b_pad = {
	.get_fmt = b_get,
	.set_fmt = b_set,
	.link_validate = v4l2_subdev_link_validate_default,
};
static const struct v4l2_subdev_ops b_ops = { .video = &p_video, .pad = &b_pad };
static const struct media_entity_operations b_media = { .link_validate = v4l2_subdev_link_validate };

/* ---- the video device ---- */

static int v_validate(struct media_link *link)
{
	if (st.bridge.fmt.width != st.pix.width || st.bridge.fmt.height != st.pix.height) {
		dev_info(st.dev, "the parts do not agree\n");
		return -EPIPE;
	}
	return 0;
}

static const struct media_entity_operations v_media = { .link_validate = v_validate };

static void paint(struct work_struct *work)
{
	struct buffer *b;
	u32 x, y;

	schedule_delayed_work(&st.work, HZ / 30);
	spin_lock_irq(&st.list_lock);
	b = list_first_entry_or_null(&st.list, struct buffer, list);
	if (b)
		list_del(&b->list);
	spin_unlock_irq(&st.list_lock);
	/* A real one goes on without a buffer, and without a signal there is no picture. */
	if (!b)
		return;
	if (!mode) {
		spin_lock_irq(&st.list_lock);
		list_add(&b->list, &st.list);
		spin_unlock_irq(&st.list_lock);
		return;
	}
	for (y = 0; y < st.pix.height; y++) {
		u32 *line = vb2_plane_vaddr(&b->vb.vb2_buf, 0) + y * st.pix.plane_fmt[0].bytesperline;

		for (x = 0; x < st.pix.width / 2; x++)
			line[x] = 0x00800080 | (((2 * x + st.count * 4) & 0xe0) | 0x10) * 0x01000100;
	}
	b->vb.sequence = st.count++;
	b->vb.field = V4L2_FIELD_NONE;
	b->vb.vb2_buf.timestamp = ktime_get_ns();
	vb2_set_plane_payload(&b->vb.vb2_buf, 0, st.pix.plane_fmt[0].sizeimage);
	vb2_buffer_done(&b->vb.vb2_buf, VB2_BUF_STATE_DONE);
}

static int q_setup(struct vb2_queue *q, unsigned int *buffers, unsigned int *planes, unsigned int sizes[], struct device *devs[])
{
	if (*planes)
		return sizes[0] < st.pix.plane_fmt[0].sizeimage ? -EINVAL : 0;
	*planes = 1;
	sizes[0] = st.pix.plane_fmt[0].sizeimage;
	return 0;
}

static int q_prepare(struct vb2_buffer *vb)
{
	return vb2_plane_size(vb, 0) < st.pix.plane_fmt[0].sizeimage ? -EINVAL : 0;
}

static void q_queue(struct vb2_buffer *vb)
{
	struct buffer *b = container_of(to_vb2_v4l2_buffer(vb), struct buffer, vb);

	spin_lock_irq(&st.list_lock);
	list_add_tail(&b->list, &st.list);
	spin_unlock_irq(&st.list_lock);
}

static void give_back(enum vb2_buffer_state state)
{
	struct buffer *b, *n;

	spin_lock_irq(&st.list_lock);
	list_for_each_entry_safe(b, n, &st.list, list) {
		list_del(&b->list);
		vb2_buffer_done(&b->vb.vb2_buf, state);
	}
	spin_unlock_irq(&st.list_lock);
}

static int q_start(struct vb2_queue *q, unsigned int count)
{
	int r = video_device_pipeline_start(&st.vdev, &st.pipe);

	if (r) {
		dev_info(st.dev, "does not start: %d\n", r);
		give_back(VB2_BUF_STATE_QUEUED);
		return r;
	}
	dev_info(st.dev, "starts with %ux%u\n", st.pix.width, st.pix.height);
	v4l2_subdev_call(&st.bridge.sd, video, s_stream, 1);
	v4l2_subdev_call(&st.receiver.sd, video, s_stream, 1);
	schedule_delayed_work(&st.work, 1);
	return 0;
}

static void q_stop(struct vb2_queue *q)
{
	cancel_delayed_work_sync(&st.work);
	v4l2_subdev_call(&st.receiver.sd, video, s_stream, 0);
	v4l2_subdev_call(&st.bridge.sd, video, s_stream, 0);
	give_back(VB2_BUF_STATE_ERROR);
	video_device_pipeline_stop(&st.vdev);
	dev_info(st.dev, "stopped after %u pictures\n", st.count);
}

static const struct vb2_ops q_ops = {
	.queue_setup = q_setup,
	.buf_prepare = q_prepare,
	.buf_queue = q_queue,
	.start_streaming = q_start,
	.stop_streaming = q_stop,
};

static int v_cap(struct file *file, void *fh, struct v4l2_capability *cap)
{
	strscpy(cap->driver, "gluur-parts", sizeof(cap->driver));
	strscpy(cap->card, "gluur-parts", sizeof(cap->card));
	return 0;
}

static const u32 formats[] = { V4L2_PIX_FMT_YUYV, V4L2_PIX_FMT_UYVY };

static int v_list(struct file *file, void *fh, struct v4l2_fmtdesc *f)
{
	if (f->index >= ARRAY_SIZE(formats))
		return -EINVAL;
	f->pixelformat = formats[f->index];
	return 0;
}

static int v_try(struct file *file, void *fh, struct v4l2_format *f)
{
	struct v4l2_pix_format_mplane *p = &f->fmt.pix_mp;
	u32 code = p->pixelformat == V4L2_PIX_FMT_UYVY ? V4L2_PIX_FMT_UYVY : V4L2_PIX_FMT_YUYV;

	p->field = V4L2_FIELD_NONE;
	return v4l2_fill_pixfmt_mp(p, code, clamp(p->width, 64u, 1920u), clamp(p->height, 64u, 1200u));
}

static int v_set(struct file *file, void *fh, struct v4l2_format *f)
{
	int r;

	if (vb2_is_busy(&st.queue))
		return -EBUSY;
	r = v_try(file, fh, f);
	if (!r)
		st.pix = f->fmt.pix_mp;
	return r;
}

static int v_get(struct file *file, void *fh, struct v4l2_format *f)
{
	f->fmt.pix_mp = st.pix;
	return 0;
}

static const struct v4l2_ioctl_ops v_ioctls = {
	.vidioc_querycap = v_cap,
	.vidioc_enum_fmt_vid_cap = v_list,
	.vidioc_try_fmt_vid_cap_mplane = v_try,
	.vidioc_s_fmt_vid_cap_mplane = v_set,
	.vidioc_g_fmt_vid_cap_mplane = v_get,
	.vidioc_reqbufs = vb2_ioctl_reqbufs,
	.vidioc_querybuf = vb2_ioctl_querybuf,
	.vidioc_qbuf = vb2_ioctl_qbuf,
	.vidioc_dqbuf = vb2_ioctl_dqbuf,
	.vidioc_streamon = vb2_ioctl_streamon,
	.vidioc_streamoff = vb2_ioctl_streamoff,
};

static const struct v4l2_file_operations v_files = {
	.owner = THIS_MODULE,
	.open = v4l2_fh_open,
	.release = vb2_fop_release,
	.unlocked_ioctl = video_ioctl2,
	.poll = vb2_fop_poll,
	.mmap = vb2_fop_mmap,
};

static int add_part(struct part *p, const struct v4l2_subdev_ops *ops, const char *name, int pads)
{
	int r;

	v4l2_subdev_init(&p->sd, ops);
	p->sd.owner = THIS_MODULE;
	p->sd.dev = st.dev;
	p->sd.flags |= V4L2_SUBDEV_FL_HAS_DEVNODE;
	p->sd.entity.function = MEDIA_ENT_F_VID_IF_BRIDGE;
	strscpy(p->sd.name, name, sizeof(p->sd.name));
	p->fmt.width = 1920;
	p->fmt.height = 1080;
	p->fmt.code = MEDIA_BUS_FMT_UYVY8_1X16;
	p->fmt.field = V4L2_FIELD_NONE;
	r = media_entity_pads_init(&p->sd.entity, pads, p->pads);
	return r ?: v4l2_device_register_subdev(&st.v4l2, &p->sd);
}

/* Only for a virtual machine that ends after the test, so an error on the way does not clean up. */
static int probe(struct platform_device *pdev)
{
	struct v4l2_format f = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE };
	int r;

	st.dev = &pdev->dev;
	mutex_init(&st.lock);
	spin_lock_init(&st.list_lock);
	INIT_LIST_HEAD(&st.list);
	INIT_DELAYED_WORK(&st.work, paint);
	st.timings = signals[2];
	st.mdev.dev = st.dev;
	strscpy(st.mdev.model, "gluur-parts", sizeof(st.mdev.model));
	media_device_init(&st.mdev);
	st.v4l2.mdev = &st.mdev;
	r = v4l2_device_register(st.dev, &st.v4l2);
	if (r)
		return r;

	st.receiver.pads[0].flags = MEDIA_PAD_FL_SOURCE;
	st.bridge.pads[0].flags = MEDIA_PAD_FL_SINK | MEDIA_PAD_FL_MUST_CONNECT;
	st.bridge.pads[1].flags = MEDIA_PAD_FL_SOURCE;
	r = add_part(&st.receiver, &r_ops, "receiver", 1) ?: add_part(&st.bridge, &b_ops, "bridge", 2);
	if (r)
		return r;
	st.receiver.sd.flags |= V4L2_SUBDEV_FL_HAS_EVENTS;
	st.bridge.sd.entity.ops = &b_media;

	f.fmt.pix_mp.width = 640;
	f.fmt.pix_mp.height = 480;
	v_try(NULL, NULL, &f);
	st.pix = f.fmt.pix_mp;
	st.queue.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
	st.queue.io_modes = VB2_MMAP | VB2_DMABUF;
	st.queue.ops = &q_ops;
	st.queue.mem_ops = &vb2_vmalloc_memops;
	st.queue.buf_struct_size = sizeof(struct buffer);
	st.queue.min_queued_buffers = 1;
	st.queue.timestamp_flags = V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC;
	st.queue.lock = &st.lock;
	st.queue.dev = st.dev;
	r = vb2_queue_init(&st.queue);
	if (r)
		return r;
	strscpy(st.vdev.name, "gluur-parts", sizeof(st.vdev.name));
	st.vdev.device_caps = V4L2_CAP_VIDEO_CAPTURE_MPLANE | V4L2_CAP_STREAMING | V4L2_CAP_IO_MC;
	st.vdev.entity.ops = &v_media;
	st.vdev.fops = &v_files;
	st.vdev.ioctl_ops = &v_ioctls;
	st.vdev.lock = &st.lock;
	st.vdev.queue = &st.queue;
	st.vdev.release = video_device_release_empty;
	st.vdev.v4l2_dev = &st.v4l2;
	st.pad.flags = MEDIA_PAD_FL_SINK | MEDIA_PAD_FL_MUST_CONNECT;
	r = media_entity_pads_init(&st.vdev.entity, 1, &st.pad);
	r = r ?: video_register_device(&st.vdev, VFL_TYPE_VIDEO, -1);
	r = r ?: media_create_pad_link(&st.receiver.sd.entity, 0, &st.bridge.sd.entity, 0,
				       MEDIA_LNK_FL_ENABLED | MEDIA_LNK_FL_IMMUTABLE);
	r = r ?: media_create_pad_link(&st.bridge.sd.entity, 1, &st.vdev.entity, 0, linked ? MEDIA_LNK_FL_ENABLED : 0);
	r = r ?: v4l2_device_register_subdev_nodes(&st.v4l2);
	r = r ?: media_device_register(&st.mdev);
	st.ready = !r;
	return r;
}

static struct platform_driver driver = {
	.probe = probe,
	.driver = { .name = "gluur-parts", .suppress_bind_attrs = true },
};

static int __init start(void)
{
	int r = platform_driver_register(&driver);

	return r ?: PTR_ERR_OR_ZERO(platform_device_register_simple("gluur-parts", -1, NULL, 0));
}
module_init(start);

MODULE_DESCRIPTION("HDMI input in three parts, for tests");
MODULE_LICENSE("GPL");
