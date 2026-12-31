// SPDX-License-Identifier: BSD-3-Clause
/*
 * What the helper for installing over USB shows on the display of the board.
 *
 * It runs from memory, before anything is on the storage, so nothing tells it which board
 * this is. The program on the computer knows that, and writes it into this file, behind the
 * mark, before it sends the file: see "Installing over USB" in README.md. Without a name, no
 * pin of a display is touched.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <common.h>
#include <g_dnl.h>
#include "panel.h"

struct gluur_usb {
	char mark[16];
	char board[16];
	u32 sectors;	/* of the image, for the bar */
	u32 nothing[3];
};

/* volatile: the values are not those that the compiler sees here. */
static volatile struct gluur_usb told __attribute__((used, section(".data.gluur_usb"), aligned(16))) = {
	.mark = { 'G', 'L', 'U', 'U', 'R', '-', 'U', 'S', 'B', '-', 'B', 'O', 'A', 'R', 'D', ':' },
};

static char board[17];
static u32 sectors, drawn;
static int writing = -1;

const char *gluur_usb_name(void)
{
	if (!strcmp(board, "picokvm"))
		return "Gluur PicoKVM";
	if (!strcmp(board, "jetkvm"))
		return "Gluur JetKVM";
	return "Gluur";
}

void gluur_usb_start(void)
{
	int i;

	for (i = 0; i < 16; i++)
		board[i] = told.board[i];
	sectors = told.sectors;
	if (board[0])
		gluur_picture(board, "usb");
}

/*
 * After each piece, of which END is the last sector and one. Writing the image comes first,
 * then somebody may read it again: each has its picture and its own bar. Reading before that
 * is only a look at what is there.
 */
void gluur_usb_progress(int write, u32 end)
{
	u32 now;

	if (!sectors || !board[0] || end > sectors || (!write && writing < 0))
		return;
	if (write != writing) {
		writing = write;
		drawn = 0;
		gluur_picture(board, write ? "installing" : "checking");
		gluur_bar(0, GLUUR_BAR_WIDTH, 0);
	}
	now = (u64)end * GLUUR_BAR_WIDTH / sectors;
	if (now > drawn) {
		gluur_bar(drawn, now, 1);
		drawn = now;
	}
}
