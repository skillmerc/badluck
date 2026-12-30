// SPDX-License-Identifier: GPL-2.0
/*
 * Pauses: a task loses the processor, as it does on a busy machine.
 *
 * A pause names a task and which of its programs, an address in that program,
 * how often the task has to arrive there first, and how long it is held.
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
#include <linux/sched/task_stack.h>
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

static bool is_for_me(const struct gh_pause *pause)
{
	return pause->pid == current->pid && pause->execs == current->self_exec_id;
}

/* The very last step before user space. */
void gh_arm(void)
{
	struct gh_task *me = &current->gh;
	int i;

	if (me->steps && me->wait_at) {
		set_trap(me->wait_at);
	} else if (me->steps || gh.followed == current) {
		current_pt_regs()->flags |= X86_EFLAGS_TF;
		gh.stepping = true;
	}
	if (!me->steps) {
		for (i = 0; i < gh.npauses; i++)
			if (gh.pauses[i].togo && is_for_me(&gh.pauses[i]))
				set_trap(gh.pauses[i].ip);
		if (me->circle && me->circle_execs == current->self_exec_id)
			set_trap(me->circle);
	}
	if (gh.ntraps)
		sync_core();
	gh_mask(GH_ONLY_OURS);
}

/* The very first step in the kernel. */
void gh_disarm(void)
{
	gh_mask(GH_NONE);
	gh.stepped = gh.stepping;
	if (gh.stepping) {
		current_pt_regs()->flags &= ~X86_EFLAGS_TF;
		gh.stepping = false;
	}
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

/*
 * A task has come to an address. Does it count as an arrival? A program that
 * waits comes by again and again, and how often is up to the real world. So
 * it does not count if it was there with the same registers since the last
 * event.
 */
bool gh_arrives(struct gh_arrivals *last, const struct pt_regs *regs)
{
	u64 state = gh_mix(gh_registers(regs), gh.logged);
	int i;

	for (i = 0; i < GH_STATES; i++)
		if (last->states[i] == state)
			return false;
	last->states[last->next++ % GH_STATES] = state;
	return true;
}

/* Let the running task do the one instruction that it is at, and come back. */
void gh_step(struct pt_regs *regs)
{
	struct gh_task *me = &current->gh;

	if (me->steps)
		return;
	me->steps = true;
	me->wait_at = after_string(regs);
}

static void step_done(void)
{
	current->gh.steps = false;
	current->gh.wait_at = 0;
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
 * The call stack of the running task. It is followed by frame pointers, so it
 * is as good as the program was built.
 */
void gh_note_stack(struct gh_stack *stack, const struct pt_regs *regs)
{
	unsigned long bp = regs->bp, next[2];

	gh_find_spot(&stack->frames[0], regs->ip);
	stack->depth = 1;
	while (stack->depth < GH_FRAMES &&
	       !copy_from_user_nofault(next, (void __user *)bp, sizeof(next)) && next[0] > bp) {
		stack->depth += gh_find_spot(&stack->frames[stack->depth], next[1]);
		bp = next[0];
	}
}

void gh_print_stack(const struct gh_stack *stack)
{
	int i;

	for (i = 0; i < stack->depth; i++)
		gh_print("@gh frame %llx %s\n", stack->frames[i].offset, stack->frames[i].file);
}

/* Is @p held at the moment? */
bool gh_is_paused(const struct task_struct *p)
{
	int i;

	if (p->gh.waits)
		return true;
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
	gh_note_stack(&pause->stack, regs);
	gh_note(GH_PAUSE, pause->ip, pause->length, 0);
	gh.pause_end = gh_next_pause_end();
	set_tsk_need_resched(current);
}

/* The processor stopped after a single instruction. True: as we had asked. */
bool gh_stepped(struct pt_regs *regs)
{
	if (!gh.stepped)
		return false;
	if (current->gh.steps)
		step_done();
	if (gh.followed == current)
		gh_follow(regs);
	current->gh.quiet = true;
	return true;
}

/* INT3 in user space. True: it was one of ours, and is gone again by now. */
bool gh_trapped(struct pt_regs *regs)
{
	struct gh_task *me = &current->gh;
	unsigned long ip = regs->ip - 1;
	bool ours = false, again = false;
	int i;

	if (me->steps && me->wait_at == ip) {
		step_done();
		ours = true;
	}
	regs->ip = ip;
	if (me->circle == ip) {
		gh_came_round(regs);
		ours = true;
		again = true;
	}
	for (i = 0; i < gh.npauses; i++) {
		struct gh_pause *pause = &gh.pauses[i];

		if (!pause->togo || !is_for_me(pause) || pause->ip != ip)
			continue;
		ours = true;
		pause->togo -= gh_arrives(&pause->last, regs);
		if (pause->togo)
			again = true;
		else
			begin_pause(pause, regs);
	}
	if (!ours) {
		regs->ip++;
		return false;
	}
	me->quiet = true;
	if (again)
		gh_step(regs);
	return true;
}

void gh_print_pauses(void)
{
	int i;

	for (i = 0; i < gh.npauses; i++) {
		struct gh_pause *pause = &gh.pauses[i];

		gh_print("@gh pause %d togo=%u event=%llu time=%llu comm=%s\n",
			 i, pause->togo, pause->event, pause->time, pause->comm);
		gh_print_stack(&pause->stack);
	}
	gh_print("@gh pauses end\n");
}
