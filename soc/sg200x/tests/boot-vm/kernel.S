/* SPDX-License-Identifier: BSD-3-Clause */
	.section .text.start, "ax"
	.globl _start
_start:
	la	sp, stack
	call	start

	.bss
	.balign	16
	.space	4096
stack:
