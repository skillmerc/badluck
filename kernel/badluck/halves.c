// SPDX-License-Identifier: GPL-2.0
/*
 * Instructions that are two steps.
 *
 * "incl counter" reads memory, adds one and writes it back. On one processor
 * nothing gets in between. On two it does, unless there is a LOCK prefix, and
 * then a count is lost: the best known race of all. We have one processor. So
 * a task that is paused at such an instruction is paused in the middle of it:
 * what it reads is taken now, and is put back just before it goes on. Nobody
 * sees that, because the instruction overwrites it at once.
 */
#include <linux/ptrace.h>
#include <linux/uaccess.h>
#include <asm/insn-eval.h>
#include "internal.h"

/* How many bytes of memory does @insn read, change and write back, unlocked? */
static int updates(struct insn *insn)
{
	u8 op = insn->opcode.bytes[0], which = X86_MODRM_REG(insn->modrm.value);
	int i, size = insn->opnd_bytes;
	insn_byte_t prefix;

	for_each_insn_prefix(insn, i, prefix)
		if (prefix == 0xf0)
			return 0;
	if (!insn->modrm.nbytes || X86_MODRM_MOD(insn->modrm.value) == 3 ||
	    insn->vex_prefix.nbytes)
		return 0;
	if (op == 0x0f) {
		switch (insn->opcode.bytes[1]) {
		case 0xb0: case 0xc0:			/* cmpxchg xadd */
			return 1;
		case 0xb1: case 0xc1:
		case 0xa4: case 0xa5: case 0xac: case 0xad: /* shld shrd */
			return size;
		case 0xba:				/* bt, and bts btr btc */
			return which > 4 ? size : 0;
		}
		return 0;
	}
	if (!(op & 1))
		size = 1;
	switch (op) {
	case 0x00 ... 0x37:				/* add or adc sbb and sub xor */
		return (op & 6) ? 0 : size;
	case 0x80: case 0x81: case 0x83:		/* the same and cmp, by a constant */
		return which < 7 ? size : 0;
	case 0xc0: case 0xc1: case 0xd0 ... 0xd3:	/* shifts */
		return size;
	case 0xf6: case 0xf7:				/* test, not neg, mul div */
		return which == 2 || which == 3 ? size : 0;
	case 0xfe: case 0xff:				/* inc dec, call jmp push */
		return which < 2 ? size : 0;
	}
	return 0;
}

/* The running task is about to be held here. True: in the middle, from now on. */
bool bl_first_half(struct pt_regs *regs)
{
	struct bl_half *half = &current->bl.half;
	unsigned char code[MAX_INSN_SIZE];
	struct insn insn;
	int got;

	pagefault_disable();
	got = insn_fetch_from_user_inatomic(regs, code);
	pagefault_enable();
	if (!got || !insn_decode_from_regs(&insn, regs, code, got))
		return false;
	half->size = updates(&insn);
	if (!half->size)
		return false;
	half->ip = regs->ip;
	half->address = insn_get_addr_ref(&insn, regs);
	if (copy_from_user_nofault(half->read, half->address, half->size))
		half->size = 0;
	else
		bl_step(regs);
	return half->size;
}

/* It goes on, unless a signal has sent it elsewhere. */
void bl_second_half(const struct pt_regs *regs)
{
	struct bl_half *half = &current->bl.half;

	/* if the page cannot be written yet, it faults first, and we are back */
	if (half->ip == regs->ip)
		copy_to_user_nofault(half->address, half->read, half->size);
}
