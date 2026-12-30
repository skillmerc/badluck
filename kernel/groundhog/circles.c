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
#include <asm/apic.h>
#include <asm/hardirq.h>
#include <asm/irq.h>
#include <asm/irq_vectors.h>
#include "internal.h"

#define A_WHILE		12500000	/* 0.2 s, in ticks of the local APIC's timer */
#define NOT_YET		(1 << 27)	/* less than 0.1 s, in real ticks of the TSC */
#define ENOUGH		(1 << 14)	/* steps after which a program is just busy */
#define FLAGS		(X86_EFLAGS_CF | X86_EFLAGS_PF | X86_EFLAGS_AF | X86_EFLAGS_ZF | \
			 X86_EFLAGS_SF | X86_EFLAGS_DF | X86_EFLAGS_OF)

/* All that the next steps of a program follow from, but memory. */
u64 gh_registers(const struct pt_regs *regs)
{
	const unsigned long *one = (const unsigned long *)regs;
	u64 state = gh_mix(gh_mix(regs->ip, regs->sp), regs->flags & FLAGS);

	while (one != &regs->orig_ax)
		state = gh_mix(state, *one++);
	return state;
}

/*
 * Has the running task been here before, and will be here again? What it is
 * like at steps 1, 2, 4, 8 and so on is kept and compared with what follows,
 * as Brent does it. Memory takes longer to look at than registers, so it is
 * looked at only twice before the next step that is kept.
 */
static bool goes_round(struct gh_circle *circle, const struct pt_regs *regs)
{
	u64 state = gh_registers(regs);

	if (circle->steps && state == circle->mark && ++circle->back <= 2) {
		u64 memory = gh_hash_writable();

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
	struct gh_task *me = &current->gh;

	this_cpu_dec(irq_stat.x86_platform_ipis);
	apic_write(APIC_TMICT, A_WHILE);
	me->quiet = true;
	if (gh.followed || me->steps || !is_power_of_2(++gh.looks))
		return;
	gh.followed = current;
	gh.found = false;
	gh.path = (struct gh_circle){ };
}

/* The interrupt's timer. Linux had it for its own clock, which is ours now. */
void gh_begin_to_look(void)
{
	x86_platform_ipi_callback = look;
	apic_write(APIC_TDCR, APIC_TDR_DIV_16);
	apic_write(APIC_LVTT, X86_PLATFORM_IPI_VECTOR);
	gh.wound = 0;
}

/* The running task did something, so it goes in no circle. */
void gh_wind_up(void)
{
	u32 low, high;
	u64 now;

	gh.followed = NULL;
	gh.looks = 0;
	asm volatile("rdtsc" : "=a" (low), "=d" (high));
	now = low | (u64)high << 32;
	if (now - gh.wound > NOT_YET) {		/* a write to the APIC is slow */
		gh.wound = now;
		apic_write(APIC_TMICT, A_WHILE);
	}
}

static void hold(struct pt_regs *regs, u64 memory)
{
	struct gh_task *me = &current->gh;
	u64 like_this = gh_mix(gh_registers(regs), memory);

	if (me->held_like != like_this)
		gh.moved = true;
	me->held_like = like_this;
	me->waits = true;
	me->passes = (struct gh_circle){ };
	gh.anybody_waits = true;
	gh.looks = 0;
	gh_step(regs);
	set_tsk_need_resched(current);
}

/* The followed task has done another step. */
void gh_follow(struct pt_regs *regs)
{
	if (!gh.found)
		gh.found = goes_round(&gh.path, regs);
	if (gh.found && gh_registers(regs) == gh.path.lowest_state) {
		gh.followed = NULL;
		current->gh.circle = regs->ip;
		current->gh.circle_execs = current->self_exec_id;
		gh_note(GH_WAIT, regs->ip, 0, 0);
		hold(regs, gh_hash_writable());
	} else if (gh.path.steps == ENOUGH) {
		gh.followed = NULL;
	}
}

/* A task has come to the point where it was held before. No need to follow it. */
void gh_came_round(struct pt_regs *regs)
{
	struct gh_task *me = &current->gh;

	gh.followed = NULL;
	if (me->passed != gh.logged)
		me->passes = (struct gh_circle){ };
	me->passed = gh.logged;
	if (goes_round(&me->passes, regs))
		hold(regs, me->passes.memory);
}

/*
 * If anything has happened since they last looked, those who wait in a circle
 * may find something new. True: they can run now.
 */
bool gh_look_again(void)
{
	struct task_struct *g, *p;

	if (!gh.anybody_waits || (!gh.moved && gh.looked == gh.logged))
		return false;
	gh.looked = gh.logged;
	gh.moved = false;
	gh.anybody_waits = false;
	for_each_process_thread(g, p)
		p->gh.waits = false;
	set_tsk_need_resched(current);
	return true;
}
