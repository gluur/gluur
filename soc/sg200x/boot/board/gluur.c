// SPDX-License-Identifier: BSD-3-Clause
/*
 * The command "gluur" of U-Boot, for uEnv.txt: the small display, the button, and the SD
 * card as a USB drive.
 *
 *     gluur find                   looks for the display, and puts its name into gluur_screen
 *     gluur show DISPLAY SCREEN    a screen of screen.c
 *     gluur button DISPLAY         true if a person held the button for 10 seconds, and let go
 *     gluur drive DISPLAY          the whole card as a USB drive. Then the device restarts
 *
 * DISPLAY is "cube" or "pcie". With anything else, no pin of the board is touched. How it is
 * found, and why that is safe: screen.h.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <common.h>
#include <command.h>
#include <env.h>
#include <time.h>
#include <linux/delay.h>
#include "screen.h"

#define HOLD_MS		10000
#define STUCK_MS	60000

static int known(const char *name)
{
	return !strcmp(name, "cube") || !strcmp(name, "pcie");
}

#ifdef CONFIG_TARGET_QEMU_VIRT
/* For the tests: a machine without a display, without a button and without a USB port. */
void screen_lines(enum screen_lines which) {}
void screen_pull(enum screen_line line, int low) {}
void screen_reset(int active) {}
void screen_wait_us(unsigned int us) { udelay(us); }
int screen_high(enum screen_line line) { return 1; }
static void light(int on) {}

/* test_found: the display that the search finds. */
static const char *find(void)
{
	const char *name = env_get("test_found");

	return name ? name : "none";
}

/* test_display: "show" answers as if there was a display. */
static int show(const char *name, const char *what)
{
	int answer = screen_show(name, what, 0);

	printf("gluur: show %s %s\n", name, what);
	return known(name) && env_get("test_display") ? 0 : answer;
}

/* test_button: so many ms after the start of the command, the button goes up. */
static int pressed(void)
{
	static ulong begin;

	begin = begin ? begin : get_timer(0);
	return get_timer(begin) < env_get_ulong("test_button", 10, 0);
}

static int drive(const char *name)
{
	if (env_get("test_no_usb"))
		return -1;
	puts("gluur: the drive is open\n");
	for (;;)
		;
}
#else
#include <blk.h>
#include <cpu_func.h>
#include <g_dnl.h>
#include <mmc.h>
#include <usb.h>
#include <usb_mass_storage.h>
#include <asm/csr.h>
#include <asm/io.h>
#include "mmio.h"

static int show(const char *name, const char *what)
{
	return screen_show(name, what, 0);
}

static const char *find(void)
{
	return screen_search();
}

#define GPIOA		0x03020000
#define LEVEL		0x00
#define DIRECTION	0x04
#define INPUT		0x50
#define LIGHT		BIT(14)
#define CLOCK		BIT(15)
#define RESET		BIT(22)
#define DATA		BIT(27)
#define BUTTON		BIT(30)
#define BUTTON_PIN	0x03001078

/* The display of an alpha board, at lines that go to the Wi-Fi chip on the later boards */
#define PWR_GPIO	0x05021000
#define ALPHA_CLOCK	BIT(18)
#define ALPHA_RESET	BIT(19)
#define ALPHA_DATA	BIT(21)
static const u32 alpha_pins[] = { 0x030010d0, 0x030010d4, 0x030010dc };

static u32 gpio = GPIOA, clock = CLOCK, data = DATA, reset = RESET;

/* The pins of the alpha are GPIO only during the question. */
void screen_lines(enum screen_lines which)
{
	static u32 before[ARRAY_SIZE(alpha_pins)];
	int i, other = which == SCREEN_ALPHA;

	if (other)
		mmio_clrbits_32(PWR_GPIO + DIRECTION, ALPHA_CLOCK | ALPHA_DATA | ALPHA_RESET);
	for (i = 0; i < ARRAY_SIZE(alpha_pins); i++) {
		if (other)
			before[i] = mmio_read_32(alpha_pins[i]);
		mmio_write_32(alpha_pins[i], other ? 3 : before[i]);
	}
	if (!other)
		mmio_clrbits_32(PWR_GPIO + DIRECTION, ALPHA_CLOCK | ALPHA_DATA | ALPHA_RESET);
	gpio = other ? PWR_GPIO : GPIOA;
	clock = other ? ALPHA_CLOCK : CLOCK;
	data = other ? ALPHA_DATA : DATA;
	reset = other ? ALPHA_RESET : RESET;
}

/* cvi_board_init.c made GPIO of the shared pins, as inputs. The chip never drives a line high. */
void screen_pull(enum screen_line line, int low)
{
	u32 pin = line == SCREEN_CLOCK ? clock : data;

	if (low) {
		mmio_clrbits_32(gpio + LEVEL, pin);
		mmio_setbits_32(gpio + DIRECTION, pin);
	} else {
		mmio_clrbits_32(gpio + DIRECTION, pin);
	}
}

int screen_high(enum screen_line line)
{
	return !!(mmio_read_32(gpio + INPUT) & (line == SCREEN_CLOCK ? clock : data));
}

void screen_reset(int active)
{
	if (active)
		mmio_clrbits_32(gpio + LEVEL, reset);
	else
		mmio_setbits_32(gpio + LEVEL, reset);
	mmio_setbits_32(gpio + DIRECTION, reset);
}

void screen_wait_us(unsigned int us)
{
	/* Also before the timer of U-Boot runs. One tick more, because the first one is not whole. */
	u64 end = csr_read(CSR_TIME) + (u64)us * (SYS_COUNTER_FREQ_IN_SECOND / 1000000) + 1;

	while (csr_read(CSR_TIME) < end)
		;
}

static void light(int on)
{
	if (on)
		mmio_setbits_32(GPIOA + LEVEL, LIGHT);
	else
		mmio_clrbits_32(GPIOA + LEVEL, LIGHT);
}

static int pressed(void)
{
	static int ready;

	if (!ready) {
		mmio_clrbits_32(GPIOA + DIRECTION, BUTTON);
		mmio_write_32(BUTTON_PIN, 3);
		udelay(100);
		ready = 1;
	}
	return !(mmio_read_32(GPIOA + INPUT) & BUTTON);
}

/* ---- The card as a USB drive ---- */

/* It ends when the computer ejects it, or after so long without reading and writing. */
#define IDLE_MS		(60 * 60 * 1000)
/* The picture goes to another place. */
#define MOVE_MS		(5 * 1000)

extern int fsg_ejected;		/* f_mass_storage.c, from our patch */
static ulong last_transfer, last_move;
static unsigned int moves;
static const char *display;

/* The port in numbers for the serial line, if a computer does not find the drive. */
#define USB		0x04340000
#define USB_ADDRESS	0x800

static void usb_clocks(void)
{
	printf("gluur: usb clocks %08x %08x bypass %08x resets %08x phy %08x\n",
	       mmio_read_32(0x03002004), mmio_read_32(0x03002008), mmio_read_32(0x03002030),
	       mmio_read_32(0x03003000), mmio_read_32(0x03000048));
}

static void usb_state(void)
{
	static const u16 registers[] = {
		0x040, 0x048, 0x04c, 0x050,	/* version of the core, and what it has */
		0x000, 0x008, 0x00c, 0x010, 0x014,	/* session, AHB, USB, reset, events */
		0x800, 0x804, 0x808, 0xb00,	/* address, connected, speed, endpoint 0 */
	};
	int i;

	puts("gluur: usb");
	for (i = 0; i < ARRAY_SIZE(registers); i++)
		printf(" %03x=%08x", registers[i], mmio_read_32(USB + registers[i]));
	puts("\n");
}

/* Says once that the computer gave the drive a number, as it does with every device. */
static void usb_found(void)
{
	static u32 before;
	u32 now = mmio_read_32(USB + USB_ADDRESS) >> 4 & 0x7f;

	if (now && !before)
		printf("gluur: the computer found the drive, %s speed\n",
		       mmio_read_32(USB + 0x808) & 6 ? "full" : "high");
	before = now;
}

static int drive_read(struct ums *u, ulong start, lbaint_t count, void *to)
{
	last_transfer = get_timer(0);
	return blk_dread(&u->block_dev, start, count, to);
}

static int drive_write(struct ums *u, ulong start, lbaint_t count, const void *from)
{
	last_transfer = get_timer(0);
	return blk_dwrite(&u->block_dev, start, count, from);
}

/* f_mass_storage.c asks this again and again while it waits. "No" ends the drive. */
int g_dnl_board_usb_cable_connected(void)
{
	usb_found();
	if (get_timer(last_move) > MOVE_MS) {
		last_move = get_timer(0);
		if (moves < 2)
			usb_state();
		screen_show(display, "drive", ++moves);
	}
	return get_timer(last_transfer) < IDLE_MS;
}

static int drive(const char *name)
{
	static struct ums card;
	struct blk_desc *device = blk_get_dev("mmc", 0);
	const char *why = "ejected";
	ulong end;

	if (!device || device->blksz != SECTOR_SIZE || !device->lba)
		return -1;
	card.read_sector = drive_read;
	card.write_sector = drive_write;
	card.num_sectors = device->lba;
	card.name = "SD card";
	card.block_dev = *device;

	display = name;
	last_transfer = last_move = get_timer(0);
	usb_clocks();
	if (usb_gadget_initialize(0))
		return -1;
	g_dnl_set_product("Gluur SD card");
	if (fsg_init(&card, 1, 0) || g_dnl_register("usb_dnl_ums")) {
		usb_gadget_release(0);
		return -1;
	}
	if (known(name))
		light(1);
	screen_show(name, "drive", 0);
	puts("gluur: the drive is open\n");
	usb_clocks();
	usb_state();
	while (!fsg_ejected) {
		usb_gadget_handle_interrupts(0);
		if (fsg_main_thread(NULL)) {
			why = get_timer(last_transfer) < IDLE_MS ? "stopped at the serial line" : "not used for an hour";
			break;
		}
		if (!g_dnl_board_usb_cable_connected()) {
			why = "not used for an hour";
			break;
		}
	}
	/* The computer still gets the answer to its last command. */
	for (end = get_timer(0); fsg_ejected && get_timer(end) < 500;)
		usb_gadget_handle_interrupts(0);
	printf("gluur: the drive is closed, %s\n", why);
	g_dnl_unregister();
	usb_gadget_release(0);
	mdelay(500);
	do_reset(NULL, 0, 0, NULL);
	return 0;
}
#endif

static int held(const char *name)
{
	ulong begin = get_timer(0), now;

	if (!pressed())
		return 0;
	puts("gluur: button\n");
	screen_show(name, "hold", 0);
	while ((now = get_timer(begin)) < HOLD_MS) {
		light(now / 500 & 1);
		if (!pressed()) {
			light(0);
			return 0;
		}
		mdelay(5);
	}
	screen_show(name, "release", 0);
	while (pressed()) {
		now = get_timer(begin);
		light(now / 100 & 1);
		if (now > STUCK_MS) {
			puts("gluur: the button is stuck\n");
			light(0);
			return 0;
		}
		mdelay(5);
	}
	light(0);
	return 1;
}

static int do_gluur(struct cmd_tbl *cmdtp, int flag, int argc, char *const argv[])
{
	const char *name = argc > 2 ? argv[2] : "";

	if (argc == 2 && !strcmp(argv[1], "find")) {
		name = find();
		printf("gluur: display %s\n", name);
		return env_set("gluur_screen", name) ? CMD_RET_FAILURE : CMD_RET_SUCCESS;
	}
	if (argc == 4 && !strcmp(argv[1], "show"))
		return show(name, argv[3]) ? CMD_RET_FAILURE : CMD_RET_SUCCESS;
	if (argc == 3 && !strcmp(argv[1], "button"))
		return known(name) && held(name) ? CMD_RET_SUCCESS : CMD_RET_FAILURE;
	if (argc == 3 && !strcmp(argv[1], "drive")) {
		if (drive(name))
			puts("gluur: no USB drive\n");
		return CMD_RET_FAILURE;
	}
	return CMD_RET_USAGE;
}

U_BOOT_CMD(gluur, 4, 0, do_gluur, "display, button and USB drive of the board",
	   "find\n"
	   "gluur show DISPLAY SCREEN\n"
	   "gluur button DISPLAY\n"
	   "gluur drive DISPLAY");
