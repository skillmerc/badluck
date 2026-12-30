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

/* The running task is about to be held here. True: in the middle, from now on. */
bool bl_first_half(struct pt_regs *regs)
{
	struct bl_half *half = &current->bl.half;
	struct insn insn;

	half->size = bl_read_instruction(&insn, regs) ? bl_updates(&insn) : 0;
	if (!half->size)
		return false;
	half->address = insn_get_addr_ref(&insn, regs);
	if (copy_from_user_nofault(half->read, half->address, half->size))
		half->size = 0;
	else
		bl_step(regs);
	return half->size;
}

/* It goes on. */
void bl_second_half(void)
{
	struct bl_half *half = &current->bl.half;

	/* if the page cannot be written yet, it faults first, and we are back */
	copy_to_user_nofault(half->address, half->read, half->size);
}
