// SPDX-License-Identifier: GPL-2.0
/*
 * Pauses: a task loses the processor, as it does on a busy machine.
 *
 * A pause names a task and which of its programs, an address in that program,
 * how often the task has to arrive there first, and how long it is held. In
 * another future the task with that number can be another program. So a pause
 * also has a sum of the code that it was found with. It can also be for any
 * task, and for a range of arrivals: a search does not know at first which one
 * of a thousand matters.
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
#include <linux/sched/signal.h>
#include <linux/sched/task_stack.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>
#include <asm/insn.h>
#include <asm/pgtable.h>
#include <asm/sync_core.h>
#include <asm/text-patching.h>
#include <asm/vdso.h>
#include "internal.h"

/* The vDSO is code of programs, but one of the kernel's constants too. This is a view of it that can be written to. */
static u8 *vdso;

bool bl_open_vdso(void)
{
	struct page *pages[8];
	int i, n = PFN_DOWN(vdso_image_64.size);

	if (WARN_ON(n > ARRAY_SIZE(pages)))
		return false;
	for (i = 0; i < n; i++)
		pages[i] = phys_to_page(__pa_symbol(vdso_image_64.data) + PFN_PHYS(i));
	vdso = vmap(pages, n, VM_MAP, PAGE_KERNEL);
	return vdso;
}

/* Where can the code at this address of the running program be changed? NULL: it is not in memory. */
static u8 *code_at(unsigned long ip)
{
	unsigned int level;
	pte_t *pte = lookup_address_in_pgd(pgd_offset(current->mm, ip), ip, &level);
	u64 address, in_vdso;

	if (!pte || !pte_present(*pte))
		return NULL;
	address = PFN_PHYS(pte_pfn(*pte)) + (ip & ~page_level_mask(level));
	in_vdso = address - __pa_symbol(vdso_image_64.data);
	return in_vdso < vdso_image_64.size ? vdso + in_vdso : phys_to_virt(address);
}

/* A short sum of the code at this address of the running program. 0: it is not in memory. */
u16 bl_sum_code(unsigned long ip)
{
	const u8 *code = code_at(ip);
	u64 bytes = 0;

	if (!code)
		return 0;
	memcpy(&bytes, code, min(sizeof(bytes), PAGE_SIZE - offset_in_page(ip)));
	return bl_mix(bytes, 1) | 1;
}

static void set_trap(unsigned long ip)
{
	struct bl_trap *trap = &bl.traps[bl.ntraps];

	/* code that is not mapped yet: the task faults first, then we are back */
	trap->code = code_at(ip);
	if (!trap->code)
		return;
	trap->was = *trap->code;
	if (trap->was == INT3_INSN_OPCODE)
		return;
	*trap->code = INT3_INSN_OPCODE;
	bl.ntraps++;
}

static void step_done(void)
{
	current->bl.steps = false;
	current->bl.half.size = 0;
	bl_close_again();
}

static bool is_for_me(struct bl_pause *pause)
{
	if (pause->arrived == pause->last)
		return false;
	if (pause->pid && (pause->pid != current->pid || pause->execs != current->self_exec_id))
		return false;
	if (bl_sum_code(pause->ip) != pause->code)
		return false;
	pause->known = true;
	return true;
}

/*
 * The running task has arrived there. Is it held this time? What the coin says
 * follows from the number of the arrival, so it stays the same when the range
 * becomes smaller.
 */
static bool is_now(struct bl_pause *pause)
{
	u32 n = ++pause->arrived;

	if (n < pause->first)
		return false;
	return pause->first == pause->last || bl_mix(bl_mix(bl.seed, pause->ip), n) & (1 << 20);
}

/* The very last step before user space. */
void bl_arm(void)
{
	struct pt_regs *regs = current_pt_regs();
	struct bl_task *me = &current->bl;
	unsigned long mine = 0;
	int i;

	bl_change_guest();
	if (me->steps && regs->ip != me->step_from)
		step_done();		/* a system call, or a signal sent it elsewhere */
	if (me->half.size)
		bl_second_half();
	if (bl.followed == current || (me->steps && !me->step_to)) {
		regs->flags |= X86_EFLAGS_TF;
		bl.stepping = true;
	} else if (me->steps) {
		set_trap(me->step_to);
	}
	if (!me->steps) {
		for (i = 0; i < bl.npauses; i++)
			if (is_for_me(&bl.pauses[i]))
				__set_bit(i, &mine);
		for_each_set_bit(i, &mine, BL_PAUSES)
			set_trap(bl.pauses[i].ip);
		if (me->circle && me->circle_execs == current->self_exec_id)
			set_trap(me->circle);
	}
	if (bl.ntraps)
		sync_core();
	bl_mask(BL_ONLY_OURS);
}

/* The very first step in the kernel. */
void bl_disarm(void)
{
	bl_mask(BL_NONE);
	bl.stepped = bl.stepping;
	if (bl.stepping) {
		current_pt_regs()->flags &= ~X86_EFLAGS_TF;
		bl.stepping = false;
	}
	while (bl.ntraps) {
		struct bl_trap *trap = &bl.traps[--bl.ntraps];

		/* a compiler in the program may have put new code there */
		if (*trap->code == INT3_INSN_OPCODE)
			*trap->code = trap->was;
	}
}

/*
 * A task has come to an address. Does it count as an arrival? A program that
 * waits comes by again and again, and how often is up to the real world. So
 * it does not count if it was there with the same registers since the last
 * event.
 */
bool bl_arrives(struct bl_arrivals *last, const struct pt_regs *regs)
{
	u32 state = bl_mix(bl_registers(regs), bl.logged);
	int i;

	for (i = 0; i < BL_STATES; i++)
		if (last->states[i] == state)
			return false;
	last->states[last->next++ % BL_STATES] = state;
	return true;
}

/*
 * Let the running task do the one instruction that it is at, and come back.
 *
 * The processor can stop after an instruction by itself, but the hypervisor
 * wants to know of each such stop. In a nested machine that takes 50 us, and a
 * trap at the next instruction takes one.
 */
void bl_step(struct pt_regs *regs)
{
	struct bl_task *me = &current->bl;
	struct insn insn;

	if (me->steps)
		return;
	me->steps = true;
	me->step_from = regs->ip;
	me->step_to = 0;
	if (bl_read_instruction(&insn, regs))
		me->step_to = bl_after(&insn, regs);
}

/* An address as the host can look it up: a file and an offset in it. */
bool bl_find_spot(struct bl_spot *spot, unsigned long ip)
{
	struct vm_area_struct *vma = vma_lookup(current->mm, ip);
	char *path;

	spot->offset = ip;
	strscpy(spot->file, "?", sizeof(spot->file));
	if (vma && vma->vm_ops && vma->vm_ops->name) {	/* the vDSO */
		strscpy(spot->file, vma->vm_ops->name(vma), sizeof(spot->file));
		spot->offset = ip - vma->vm_start;
		return true;
	}
	if (!vma || !vma->vm_file)
		return false;
	path = d_path(&vma->vm_file->f_path, bl.out, sizeof(bl.out));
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
void bl_note_stack(struct bl_stack *stack, const struct pt_regs *regs)
{
	unsigned long bp = regs->bp, next[2];

	bl_find_spot(&stack->frames[0], regs->ip);
	stack->depth = 1;
	while (stack->depth < BL_FRAMES &&
	       !copy_from_user_nofault(next, (void __user *)bp, sizeof(next)) && next[0] > bp) {
		stack->depth += bl_find_spot(&stack->frames[stack->depth], next[1]);
		bp = next[0];
	}
}

void bl_print_stack(const struct bl_stack *stack)
{
	int i;

	for (i = 0; i < stack->depth; i++)
		bl_print("@bl frame %llx %s\n", stack->frames[i].offset, stack->frames[i].file);
}

/* Is @p held at the moment? */
bool bl_is_paused(const struct task_struct *p)
{
	return p->bl.waits || p->bl.held_until > bl.now;
}

/* When does the next pause end? 0: none is on. */
u64 bl_next_pause_end(void)
{
	struct task_struct *g, *p;
	u64 next = 0;

	for_each_process_thread(g, p)
		if (p->bl.held_until > bl.now && (!next || p->bl.held_until < next))
			next = p->bl.held_until;
	return next;
}

/* The running task has arrived. It leaves the processor on its way out. */
static void begin_pause(struct bl_pause *pause, struct pt_regs *regs)
{
	pause->held++;
	pause->who = current->pid;
	pause->event = bl.logged;
	pause->time = bl.now - bl.began;
	current->bl.held_until = bl.now + pause->length;
	strscpy(pause->comm, current->comm, sizeof(pause->comm));
	bl_note_stack(&pause->stack, regs);
	pause->halfway = bl_first_half(regs);
	bl_note(BL_PAUSE, pause->ip, pause->length, 0);
	bl.pause_end = bl_next_pause_end();
	set_tsk_need_resched(current);
}

/* The processor stopped after a single instruction. True: as we had asked. */
bool bl_stepped(struct pt_regs *regs)
{
	if (!bl.stepped)
		return false;
	if (current->bl.steps)
		step_done();
	if (bl.followed == current)
		bl_follow(regs);
	current->bl.quiet = true;
	return true;
}

/* INT3 in user space. True: it was one of ours, and is gone again by now. */
bool bl_trapped(struct pt_regs *regs)
{
	struct bl_task *me = &current->bl;
	unsigned long ip = regs->ip - 1;
	bool ours = false, again = false;
	int i;

	if (me->steps && me->step_to == ip) {
		step_done();
		ours = true;
	}
	regs->ip = ip;
	if (me->circle == ip) {
		bl_came_round(regs);
		ours = true;
		again = true;
	}
	for (i = 0; i < bl.npauses; i++) {
		struct bl_pause *pause = &bl.pauses[i];

		if (pause->ip != ip || !is_for_me(pause))
			continue;
		ours = true;
		if (bl_arrives(&pause->recent, regs) && is_now(pause))
			begin_pause(pause, regs);
		if (pause->arrived < pause->last)
			again = true;
	}
	if (!ours) {
		regs->ip++;
		return false;
	}
	me->quiet = true;
	if (again)
		bl_step(regs);
	return true;
}

void bl_print_pauses(void)
{
	int i;

	for (i = 0; i < bl.npauses; i++) {
		struct bl_pause *pause = &bl.pauses[i];

		bl_print("@bl pause %d known=%d event=%llu time=%llu halfway=%d arrived=%u held=%u who=%u comm=%s\n",
			 i, pause->known, pause->event, pause->time, pause->halfway,
			 pause->arrived, pause->held, pause->who, pause->comm);
		bl_print_stack(&pause->stack);
	}
	bl_print("@bl pauses end\n");
}
