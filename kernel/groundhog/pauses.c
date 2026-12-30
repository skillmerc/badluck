// SPDX-License-Identifier: GPL-2.0
/*
 * Pauses: a task loses the processor, as it does on a busy machine.
 *
 * A pause names a task, an address in its program, how often the task has to
 * arrive there first, and how long it is held.
 *
 * A run in a fixed order with a few delays put in is what Emmi, Qadeer and
 * Rakamaric call "Delay-Bounded Scheduling" (POPL 2011). They found that few
 * bugs need more than one or two delays.
 *
 * To notice an arrival we put a trap there: INT3, one byte, in the program's
 * code. It is there only while the task that it is for is in user space.
 * Programs share their code, and nobody else must see it. The processor has
 * breakpoints of its own for this, but in a nested guest a write to the debug
 * registers is lost about once in forty thousand times. A replay that goes
 * wrong now and then is none.
 */
#include <linux/dcache.h>
#include <linux/fs.h>
#include <linux/io.h>
#include <linux/mm.h>
#include <linux/ptrace.h>
#include <linux/uaccess.h>
#include <asm/pgtable.h>
#include <asm/sync_core.h>
#include <asm/text-patching.h>
#include "internal.h"

static void set_trap(unsigned long ip)
{
	struct gh_trap *trap = &gh.traps[gh.ntraps];
	unsigned int level;
	pte_t *pte = lookup_address_in_pgd(pgd_offset(current->mm, ip), ip, &level);

	/* code that is not mapped yet: the task faults first, then we are back */
	if (!pte || !pte_present(*pte))
		return;
	trap->code = phys_to_virt(PFN_PHYS(pte_pfn(*pte)) + (ip & ~page_level_mask(level)));
	trap->was = *trap->code;
	if (trap->was == INT3_INSN_OPCODE)
		return;
	*trap->code = INT3_INSN_OPCODE;
	gh.ntraps++;
}

/* The very last step before user space. */
void gh_arm(void)
{
	struct gh_task *me = &current->gh;
	int i;

	if (me->steps) {
		if (me->wait_at)
			set_trap(me->wait_at);
	} else {
		for (i = 0; i < gh.npauses; i++)
			if (gh.pauses[i].togo && gh.pauses[i].pid == current->pid)
				set_trap(gh.pauses[i].ip);
	}
	if (gh.ntraps)
		sync_core();
}

/* The very first step in the kernel. */
void gh_disarm(void)
{
	while (gh.ntraps) {
		struct gh_trap *trap = &gh.traps[--gh.ntraps];

		*trap->code = trap->was;
	}
}

/*
 * A string instruction with a repeat prefix can be stopped after every round,
 * which takes long. Where does the instruction after it begin? 0: this is none.
 */
static unsigned long after_string(struct pt_regs *regs)
{
	bool repeats = false;
	u8 code[4];
	int i;

	if (copy_from_user_nofault(code, (void __user *)regs->ip, sizeof(code)))
		return 0;
	for (i = 0; i < sizeof(code); i++) {
		if (code[i] == 0xf2 || code[i] == 0xf3)
			repeats = true;
		else if (code[i] != 0x66 && (code[i] & 0xf0) != 0x40)
			break;
	}
	if (!repeats || i == sizeof(code))
		return 0;
	if ((code[i] >= 0xa4 && code[i] <= 0xa7) || (code[i] >= 0xaa && code[i] <= 0xaf))
		return regs->ip + i + 1;
	return 0;
}

/* Let the running task do the one instruction that it is at, and come back. */
void gh_step(struct pt_regs *regs)
{
	struct gh_task *me = &current->gh;

	if (me->steps)
		return;
	me->steps = true;
	me->wait_at = after_string(regs);
	if (!me->wait_at)
		regs->flags |= X86_EFLAGS_TF;
}

static void step_done(struct pt_regs *regs)
{
	struct gh_task *me = &current->gh;

	me->steps = false;
	me->wait_at = 0;
	me->quiet = true;
	regs->flags &= ~X86_EFLAGS_TF;
	gh_close_again();
}

/* An address as the host can look it up: a file and an offset in it. */
bool gh_find_spot(struct gh_spot *spot, unsigned long ip)
{
	struct vm_area_struct *vma = vma_lookup(current->mm, ip);
	char *path;

	spot->offset = ip;
	strscpy(spot->file, "?", sizeof(spot->file));
	if (!vma || !vma->vm_file)
		return false;
	path = d_path(&vma->vm_file->f_path, gh.out, sizeof(gh.out));
	if (IS_ERR(path))
		return false;
	strscpy(spot->file, path, sizeof(spot->file));
	spot->offset = ip - vma->vm_start + ((u64)vma->vm_pgoff << PAGE_SHIFT);
	return true;
}

/*
 * The call stack. It is followed by frame pointers, so it is as good as the
 * program was built.
 */
static void note_stack(struct gh_pause *pause, struct pt_regs *regs)
{
	unsigned long bp = regs->bp, next[2];

	gh_find_spot(&pause->stack[0], pause->ip);
	pause->depth = 1;
	while (pause->depth < GH_FRAMES &&
	       !copy_from_user_nofault(next, (void __user *)bp, sizeof(next)) && next[0] > bp) {
		pause->depth += gh_find_spot(&pause->stack[pause->depth], next[1]);
		bp = next[0];
	}
}

/* Is @p held at the moment? */
bool gh_is_paused(const struct task_struct *p)
{
	int i;

	for (i = 0; i < gh.npauses; i++)
		if (gh.pauses[i].pid == p->pid && gh.pauses[i].over > gh.now)
			return true;
	return false;
}

/* When does the next pause end? 0: none is on. */
u64 gh_next_pause_end(void)
{
	u64 next = 0;
	int i;

	for (i = 0; i < gh.npauses; i++)
		if (gh.pauses[i].over > gh.now && (!next || gh.pauses[i].over < next))
			next = gh.pauses[i].over;
	return next;
}

/* The running task has arrived. It leaves the processor on its way out. */
static void begin_pause(struct gh_pause *pause, struct pt_regs *regs)
{
	pause->event = gh.logged;
	pause->time = gh.now - gh.began;
	pause->over = gh.now + pause->length;
	strscpy(pause->comm, current->comm, sizeof(pause->comm));
	note_stack(pause, regs);
	gh_note(GH_PAUSE, pause->ip, pause->length, 0);
	gh.pause_end = gh_next_pause_end();
	set_tsk_need_resched(current);
}

/* The processor stopped after a single instruction. True: as we had asked. */
bool gh_stepped(struct pt_regs *regs)
{
	if (!current->gh.steps || !(regs->flags & X86_EFLAGS_TF))
		return false;
	step_done(regs);
	return true;
}

/* INT3 in user space. True: it was one of ours, and is gone again by now. */
bool gh_trapped(struct pt_regs *regs)
{
	unsigned long ip = regs->ip - 1;
	bool ours = false, again = false;
	int i;

	if (current->gh.steps && current->gh.wait_at == ip) {
		step_done(regs);
		ours = true;
	}
	for (i = 0; i < gh.npauses; i++) {
		struct gh_pause *pause = &gh.pauses[i];

		if (!pause->togo || pause->pid != current->pid || pause->ip != ip)
			continue;
		ours = true;
		if (--pause->togo)
			again = true;
		else
			begin_pause(pause, regs);
	}
	if (!ours)
		return false;
	regs->ip = ip;
	current->gh.quiet = true;
	if (again)
		gh_step(regs);
	return true;
}

void gh_print_pauses(void)
{
	int i, j;

	for (i = 0; i < gh.npauses; i++) {
		struct gh_pause *pause = &gh.pauses[i];

		gh_print("@gh pause %d togo=%u event=%llu time=%llu comm=%s\n",
			 i, pause->togo, pause->event, pause->time, pause->comm);
		for (j = 0; j < pause->depth; j++)
			gh_print("@gh frame %llx %s\n", pause->stack[j].offset, pause->stack[j].file);
	}
	gh_print("@gh pauses end\n");
}
