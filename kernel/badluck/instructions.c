// SPDX-License-Identifier: GPL-2.0
/*
 * What an instruction does, as far as badluck has to know it.
 */
#include <linux/ptrace.h>
#include <linux/uaccess.h>
#include <asm/insn-eval.h>
#include "internal.h"

/* Read the instruction that the running task is at. */
bool bl_read_instruction(struct insn *insn, struct pt_regs *regs)
{
	unsigned char code[MAX_INSN_SIZE];
	int got;

	pagefault_disable();
	got = insn_fetch_from_user_inatomic(regs, code);
	pagefault_enable();
	return got > 0 && insn_decode_from_regs(insn, regs, code, got);
}

/* The address that a call or a jump finds in a register or in memory. */
static unsigned long read_target(struct insn *insn, struct pt_regs *regs)
{
	unsigned long target = 0;
	int offset;

	if (X86_MODRM_MOD(insn->modrm.value) == 3) {
		offset = insn_get_modrm_rm_off(insn, regs);
		return offset < 0 ? 0 : regs_get_register(regs, offset);
	}
	copy_from_user_nofault(&target, insn_get_addr_ref(insn, regs), sizeof(target));
	return target;
}

/* Where will the running task be after this instruction? 0: only the processor knows. */
unsigned long bl_after(struct insn *insn, struct pt_regs *regs)
{
	unsigned long next = regs->ip + insn->length, target = 0;
	u8 op = insn->opcode.bytes[0], which = X86_MODRM_REG(insn->modrm.value);

	if (insn->vex_prefix.nbytes)
		return next;
	switch (op) {
	case 0x0f:
		return (insn->opcode.bytes[1] & 0xf0) == 0x80 ? 0 : next; /* jcc */
	case 0x70 ... 0x7f: case 0xe0 ... 0xe3:		/* jcc, loop jrcxz */
	case 0xca: case 0xcb: case 0xcc: case 0xcd: case 0xcf: /* lret int3 int iret */
		return 0;
	case 0xc2: case 0xc3:				/* ret */
		copy_from_user_nofault(&target, (void __user *)regs->sp, sizeof(target));
		return target;
	case 0xe8: case 0xe9: case 0xeb:		/* call jmp */
		return next + insn->immediate.value;
	case 0xff:
		if (which == 2 || which == 4)		/* call jmp */
			return read_target(insn, regs);
		return which == 3 || which == 5 ? 0 : next; /* lcall ljmp, not inc dec push */
	}
	return next;
}

/* How many bytes of memory does it read, change and write back, unlocked? */
int bl_updates(struct insn *insn)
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
