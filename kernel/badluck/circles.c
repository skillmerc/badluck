// SPDX-License-Identifier: GPL-2.0
/*
 * Programs that wait without telling anybody.
 *
 * A program may go round in a circle until another one changes something in
 * shared memory, or until a signal comes. On a real machine the timer takes
 * the processor from it sooner or later. Here no interrupt comes, and it would
 * go round for ever.
 *
 * So one interrupt is let in after all, and only while a program runs. It
 * comes when nothing has happened for a while, on a clock of the real world,
 * and what it starts leaves no trace unless the program does go round. We
 * follow the program instruction by instruction. If it is back twice where it
 * was, with the same registers and with the same in all the memory that it can
 * write, then it will never do anything else unless somebody else does. It is
 * held at the lowest point of its circle, so when the interrupt came makes no
 * difference.
 *
 * It looks again when nobody else can run and something has happened since. A
 * trap stays at the point where it was held, and tells when it is back.
 */
#include <linux/log2.h>
#include <linux/ptrace.h>
#include <linux/sched/signal.h>
#include <linux/sizes.h>
#include <linux/string.h>
#include <asm/apic.h>
#include <asm/hardirq.h>
#include <asm/irq.h>
#include <asm/irq_vectors.h>
#include <asm/processor.h>
#include "internal.h"

#define A_WHILE		12500000	/* 0.2 s, in ticks of the local APIC's timer */
#define NOT_YET		(1 << 27)	/* less than 0.1 s, in real ticks of the TSC */
#define ENOUGH		(1 << 14)	/* steps after which a program is just busy */
#define FOR_EVER	(1 << 7)	/* looks after which we do not wait for it: 25 s */
#define FLAGS		(X86_EFLAGS_CF | X86_EFLAGS_PF | X86_EFLAGS_AF | X86_EFLAGS_ZF | \
			 X86_EFLAGS_SF | X86_EFLAGS_DF | X86_EFLAGS_OF)

/* All that the next steps of a program follow from, but memory. */
u64 bl_registers(const struct pt_regs *regs)
{
	const unsigned long *one = (const unsigned long *)regs;
	u64 state = bl_mix(bl_mix(regs->ip, regs->sp), regs->flags & FLAGS);

	while (one != &regs->orig_ax)
		state = bl_mix(state, *one++);
	return state;
}

/*
 * Has the running task been here before, and will be here again? What it is
 * like at steps 1, 2, 4, 8 and so on is kept and compared with what follows,
 * as Brent does it. Memory takes longer to look at than registers, so it is
 * looked at only twice before the next step that is kept.
 */
static bool goes_round(struct bl_circle *circle, const struct pt_regs *regs)
{
	u64 state = bl_registers(regs);

	if (circle->steps && state == circle->mark && ++circle->back <= 2) {
		u64 memory = bl_hash_writable();

		if (circle->back == 2 && memory == circle->memory)
			return true;
		circle->memory = memory;
		circle->lowest = regs->ip;
		circle->lowest_state = state;
	}
	if (regs->ip < circle->lowest ||
	    (regs->ip == circle->lowest && state < circle->lowest_state)) {
		circle->lowest = regs->ip;
		circle->lowest_state = state;
	}
	if (is_power_of_2(++circle->steps)) {
		circle->mark = state;
		circle->back = 0;
	}
	return false;
}

/* The interrupt. It says that a program has been running for a while. */
static void look(void)
{
	struct bl_task *me = &current->bl;

	this_cpu_dec(irq_stat.x86_platform_ipis);
	apic_write(APIC_TMICT, A_WHILE);
	me->quiet = true;
	if (bl.followed || me->steps)
		return;
	if (++bl.looks == FOR_EVER)
		bl_end("busy for ever", -1, NULL, 0);
	if (!is_power_of_2(bl.looks))
		return;
	bl.followed = current;
	bl.path = (struct bl_circle){ };
}

static void look_away(void)
{
	this_cpu_dec(irq_stat.x86_platform_ipis);
}

/* Which interrupts came shall not be seen, not even in what is left on the stacks. */
static noinline void sweep(void)
{
	u8 below[SZ_1K];

	memzero_explicit(below, sizeof(below));
	memset((void *)__this_cpu_read(hardirq_stack_ptr) + 8 - IRQ_STACK_SIZE, 0, IRQ_STACK_SIZE);
}

/*
 * A host rings for every device when it wakes a machine, and that waits behind
 * the mask. An AMD processor leaves the machine each time that the mask moves
 * while something waits, which is twice per system call. So let it in once.
 * Nobody listens: see common_interrupt().
 */
static void let_it_ring(void)
{
	x86_platform_ipi_callback = look_away;
	preempt_count_add(SOFTIRQ_DISABLE_OFFSET);
	bl_mask(0);
	asm volatile("sti; nop; cli" : : : "memory");
	bl_mask(BL_NONE);
	preempt_count_sub(SOFTIRQ_DISABLE_OFFSET);
	sweep();
}

/* The interrupt's timer. Linux had it for its own clock, which is ours now. */
void bl_begin_to_look(void)
{
	let_it_ring();
	x86_platform_ipi_callback = look;
	apic_write(APIC_TDCR, APIC_TDR_DIV_16);
	apic_write(APIC_LVTT, X86_PLATFORM_IPI_VECTOR);
	bl.wound = 0;
}

/* The running task did something, so it goes in no circle. */
void bl_wind_up(void)
{
	u32 low, high;
	u64 now;

	bl.followed = NULL;
	bl.looks = 0;
	asm volatile("rdtsc" : "=a" (low), "=d" (high));
	now = low | (u64)high << 32;
	if (now - bl.wound > NOT_YET) {		/* a write to the APIC is slow */
		bl.wound = now;
		apic_write(APIC_TMICT, A_WHILE);
	}
}

/*
 * Is the task at the place where it is to be held? A circle may come by an
 * address many times, so the registers have to be the lowest there as well.
 * If it was another place on each round, that would look like something new.
 */
static bool at_lowest(struct bl_circle *circle, const struct pt_regs *regs)
{
	if (!circle->found)
		circle->found = goes_round(circle, regs);
	return circle->found && bl_registers(regs) == circle->lowest_state;
}

static void hold(struct pt_regs *regs)
{
	struct bl_task *me = &current->bl;
	u64 like_this = bl_mix(bl_registers(regs), bl_hash_writable());

	if (me->held_like != like_this)
		bl.moved = true;
	me->held_like = like_this;
	me->waits = true;
	me->passes = (struct bl_circle){ };
	bl.anybody_waits = true;
	bl.looks = 0;
	bl_step(regs);
	set_tsk_need_resched(current);
}

/* The followed task has done another step. */
void bl_follow(struct pt_regs *regs)
{
	if (at_lowest(&bl.path, regs)) {
		bl.followed = NULL;
		current->bl.circle = regs->ip;
		current->bl.circle_execs = current->self_exec_id;
		bl_note(BL_WAIT, regs->ip, 0, 0);
		hold(regs);
	} else if (bl.path.steps == ENOUGH) {
		bl.followed = NULL;
	}
}

/* A task has come to the point where it was held before. No need to follow it. */
void bl_came_round(struct pt_regs *regs)
{
	struct bl_task *me = &current->bl;

	bl.followed = NULL;
	if (me->passed != bl.logged)
		me->passes = (struct bl_circle){ };
	me->passed = bl.logged;
	if (at_lowest(&me->passes, regs))
		hold(regs);
}

/*
 * If anything has happened since they last looked, those who wait in a circle
 * may find something new. True: they can run now.
 */
bool bl_look_again(void)
{
	struct task_struct *g, *p;

	if (!bl.anybody_waits || (!bl.moved && bl.looked == bl.logged))
		return false;
	bl.looked = bl.logged;
	bl.moved = false;
	bl.anybody_waits = false;
	for_each_process_thread(g, p)
		p->bl.waits = false;
	set_tsk_need_resched(current);
	return true;
}
