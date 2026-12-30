// SPDX-License-Identifier: GPL-2.0
/*
 * Which task runs.
 *
 * Every task has a priority that follows from the seed. The runnable one with
 * the highest runs until it sleeps or is paused (pauses.c). With seed 0 the
 * priorities follow the order in which tasks were made.
 *
 * On many processors tasks run side by side. A future with "turns" is like
 * that: every now and then a task that leaves the kernel is put behind all
 * others, so they all get on together.
 */
#include <linux/entry-common.h>
#include <linux/ptrace.h>
#include <linux/sched.h>
#include <linux/sched/signal.h>
#include <linux/sched/stat.h>
#include "internal.h"

/* A task that was let on so many times, while others could run, is put behind. */
#define PATIENCE	5000

static u32 first_place(struct task_struct *p)
{
	if (p->pid == 1)
		return BL_TOP;
	if (p->flags & PF_KTHREAD)	/* of these the one that was awake last: their numbers mean nothing */
		return BL_TOP - 1;
	if (!bl.seed)
		return BL_HIGH - p->pid;
	return BL_LOW + ((u32)bl_mix(bl.seed, p->pid) >> 4);
}

static void begin_task(struct task_struct *p)
{
	p->bl = (struct bl_task){ .prio = first_place(p) };
}

/* The running task has made another. */
void bl_new_task(struct task_struct *p)
{
	begin_task(p);
	if (p->mm && p->mm == current->mm)
		bl_watch_threads(p->mm);
}

void bl_order_begin(void)
{
	struct task_struct *g, *p;

	bl.low = BL_LOW;
	for_each_process_thread(g, p)
		begin_task(p);
}

/* Whoever else can, runs before @p from now on. */
void bl_put_behind(struct task_struct *p)
{
	p->bl.prio = --bl.low;
	set_tsk_need_resched(p);
}

/* A system call begins. */
void bl_enter(struct pt_regs *regs, long nr)
{
	u64 args = bl_mix(bl_mix(bl_mix(regs->di, regs->si), regs->dx), regs->r10);

	regs->r11 = regs->flags;	/* SYSCALL kept them there, with our trap flag */
	bl.now += BL_TRIP;
	bl_note(BL_ENTER, regs->ip, args, nr);
}

/* A task is on its way to user space. Interrupts are off. */
void bl_exit(struct pt_regs *regs)
{
	struct task_struct *me = current;

	if (me->bl.quiet) {
		me->bl.quiet = false;
		return;
	}
	bl_wind_up();
	bl.exits++;
	bl.now += BL_TRIP;
	bl_note(BL_EXIT, regs->ip, bl_mix(regs->ax, regs->sp), regs->orig_ax);
	if (bl.learn && (long)regs->orig_ax >= 0)
		bl_count_call(regs, regs->orig_ax);

	if (bl.exits == bl.stop)
		bl_stopped(regs);
	if (bl.now > bl.until || bl.exits > bl.most_exits)
		bl_end("out of time", -1, NULL, 0);

	if (bl.turns && nr_running() > 1 && bl_roll() % bl.turns == 0)
		bl_put_behind(me);
	/* each has a count of its own: a third one may drop in all the time, and end nobody's wait */
	if (nr_running() > 1 && ++me->bl.streak > PATIENCE) {
		me->bl.streak = 0;
		bl_put_behind(me);
		bl_look_again();
	}
	bl_deliver(regs);
}
