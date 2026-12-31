/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * In front of the packed kernel: U-Boot starts this as if it were Linux. It unpacks
 * the kernel to its own place and jumps there. So U-Boot needs to know nothing of LZ4,
 * and a kernel in an update also starts with an older fip.bin. unpack.c does the work.
 */
#define KERNEL 0x80200000

	.section .text.start, "ax"
	.globl _start
_start:
	.option push
	.option norvc
	j	1f
	.word	0
	.option pop
	/* lib/kernel_file.py reads and fills this. */
	.globl header
header:
	.ascii	"GLUURLZ4"
	.dword	payload - _start	/* where the packed kernel begins */
	.dword	0			/* its size */
	.dword	0			/* the size of the kernel */
	.dword	KERNEL

	/* Linux wants a0 and a1 as U-Boot gave them: the hart and the device tree. */
1:	mv	s0, a0
	mv	s1, a1
	csrw	sie, zero

	/*
	 * Start the watchdog of the SG200x, as the first instructions of our Linux do:
	 * 86 seconds. If anything goes wrong here, the board starts again, and U-Boot
	 * takes the other system. A machine without this watchdog traps, and then
	 * skips the instruction.
	 */
	.option push
	.option norvc
	lla	t0, skip
	csrw	stvec, t0
	li	t1, 0x03000008
	lw	t2, 0(t1)
	ori	t2, t2, 0x100
	sw	t2, 0(t1)
	li	t1, 0x03002004
	lw	t2, 0(t1)
	ori	t2, t2, 0x80
	sw	t2, 0(t1)
	li	t1, 0x03010000
	li	t2, 0xff
	sw	t2, 4(t1)
	li	t2, 0x11
	sw	t2, 0(t1)
	li	t2, 0x76
	sw	t2, 12(t1)
	fence
	lla	t0, stop
	csrw	stvec, t0

	lla	sp, stack
	lla	a0, _start
	call	unpack
	beqz	a0, stop

	li	t0, KERNEL
	mv	a0, s0
	mv	a1, s1
	fence
	fence.i
	jr	t0

	.balign	4
skip:	csrr	t3, sepc
	addi	t3, t3, 4
	csrw	sepc, t3
	sret

	/* Nothing more to do here than to wait for the watchdog. */
	.balign	4
stop:	j	stop
	.option pop

	.section .data.stack, "aw"
	.balign	16
	.space	4096
stack:

	.section .data.payload, "aw"
	.balign	16
payload:
