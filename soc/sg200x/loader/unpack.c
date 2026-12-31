// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026, The Gluur authors
// Unpacks what "lz4 -l" made: a number, then blocks of at most 8 MB, each with its size
// in front. Nothing is read or written outside the two places, whatever the data says.

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef u64 __attribute__((aligned(1), may_alias)) word;

struct header {
	u8 magic[8];
	u64 at, packed, size, to;
};

#define MAGIC 0x184c2102
#define BLOCK (8UL << 20)

static u32 number(const u8 *p)
{
	return p[0] | p[1] << 8 | p[2] << 16 | (u32)p[3] << 24;
}

// A length of 15 goes on in the next bytes, as long as they are 255.
static int length(const u8 **in, const u8 *end, u64 *n)
{
	u8 more;

	if (*n != 15)
		return 1;
	do {
		if (*in == end)
			return 0;
		more = *(*in)++;
		*n += more;
	} while (more == 255);
	return 1;
}

// Returns the end of what it wrote, or 0.
static u8 *block(const u8 *in, const u8 *end, u8 *out, u8 *limit)
{
	const u8 *from, *begin = out;
	u8 *stop;
	u64 n;
	u32 token, back;

	while (in != end) {
		token = *in++;
		n = token >> 4;
		if (!length(&in, end, &n) || n > (u64)(end - in) || n > (u64)(limit - out))
			return 0;
		stop = out + n;
		from = in;
		in += n;
		if (end - in >= 8 && limit - stop >= 8) {
			// Up to 7 bytes too many: what comes next writes over them.
			for (; out < stop; out += 8, from += 8)
				*(word *)out = *(const word *)from;
			out = stop;
		} else {
			while (out < stop)
				*out++ = *from++;
		}
		if (in == end)
			return out;

		if (end - in < 2)
			return 0;
		back = in[0] | in[1] << 8;
		in += 2;
		n = token & 15;
		if (!length(&in, end, &n))
			return 0;
		n += 4;
		if (!back || back > (u64)(out - begin) || n > (u64)(limit - out))
			return 0;
		stop = out + n;
		from = out - back;
		if (back >= 8 && limit - stop >= 8) {
			for (; out < stop; out += 8, from += 8)
				*(word *)out = *(const word *)from;
			out = stop;
		} else {
			while (out < stop)
				*out++ = *from++;
		}
	}
	return 0;
}

int unpack(const u8 *start);
int unpack(const u8 *start)
{
	const struct header *h = (const struct header *)(start + 8);
	const u8 *in = start + h->at, *end = in + h->packed;
	u8 *out = (u8 *)h->to, *last = out + h->size, *limit;
	u32 n;

	if (h->packed < 4 || number(in) != MAGIC)
		return 0;
	in += 4;
	while (in != end) {
		if (end - in < 4)
			return 0;
		n = number(in);
		in += 4;
		limit = (u64)(last - out) > BLOCK ? out + BLOCK : last;
		if (n > (u64)(end - in))
			return 0;
		out = block(in, in + n, out, limit);
		if (!out)
			return 0;
		in += n;
	}
	return out == last;
}
