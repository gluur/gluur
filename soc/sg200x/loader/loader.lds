/* SPDX-License-Identifier: BSD-3-Clause */
/* It runs wherever U-Boot puts it. The packed kernel comes right behind it. */
ENTRY(_start)
SECTIONS
{
	. = 0x82800000;
	.text : { *(.text.start) *(.text .text.*) }
	.data : { *(.rodata .rodata.* .srodata .srodata.*) *(.data .sdata .bss .sbss) *(.data.stack) *(.data.payload) }
	.got : { *(.got .got.plt) }
	.comment 0 : { *(.comment) }
	.riscv.attributes 0 : { *(.riscv.attributes) }
	.symtab 0 : { *(.symtab) }
	.strtab 0 : { *(.strtab) }
	.shstrtab 0 : { *(.shstrtab) }
}
ASSERT(SIZEOF(.got) == 0, "it must not need the linker's table of addresses")
