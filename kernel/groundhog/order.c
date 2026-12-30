// SPDX-License-Identifier: GPL-2.0
/*
 * Which task runs.
 *
 * Every task has a priority that follows from the seed. The runnable one with
 * the highest runs until it sleeps or is paused (pauses.c). With seed 0 the
 * priorities follow the order in which tasks were made.
 */
#include <linux/entry-common.h>
#include <linux/ptrace.h>
#include <linux/sched.h>
#include <linux/sched/signal.h>
#include <linux/sched/stat.h>
#include "internal.h"

/* A task that goes on for so many exits, while others could run, is put behind. */
#define PATIENCE	20000

static u32 first_place(struct task_struct *p)
{
	if ((p->flags & PF_KTHREAD) || p->pid == 1)
		return GH_TOP - p->pid;
	if (!gh.seed)
		return GH_HIGH - p->pid;
	return GH_LOW + ((u32)gh_mix(gh.seed, p->pid) >> 4);
}

void gh_new_task(struct task_struct *p)
{
	p->gh = (struct gh_task){ .prio = first_place(p) };
}

void gh_order_begin(void)
{
	struct task_struct *g, *p;

	gh.low = GH_LOW;
	for_each_process_thread(g, p)
		gh_new_task(p);
}

/* Whoever else can, runs before @p from now on. */
void gh_put_behind(struct task_struct *p)
{
	p->gh.prio = --gh.low;
	set_tsk_need_resched(p);
}

/* A system call begins. */
void gh_enter(struct pt_regs *regs, long nr)
{
	u64 args = gh_mix(gh_mix(gh_mix(regs->di, regs->si), regs->dx), regs->r10);

	regs->r11 = regs->flags;	/* SYSCALL kept them there, with our trap flag */
	gh.now += GH_TRIP;
	gh_note(GH_ENTER, regs->ip, args, nr);
}

/* A task is on its way to user space. Interrupts are off. */
void gh_exit(struct pt_regs *regs)
{
	struct task_struct *me = current;

	if (me->gh.quiet) {
		me->gh.quiet = false;
		return;
	}
	gh_wind_up();
	gh.exits++;
	gh.now += GH_TRIP;
	gh_note(GH_EXIT, regs->ip, gh_mix(regs->ax, regs->sp), regs->orig_ax);
	if (gh.learn && (long)regs->orig_ax >= 0)
		gh_count_place(regs, regs->orig_ax);

	if (gh.exits == gh.stop)
		gh_stopped(regs);
	if (gh.now > gh.until || gh.exits > gh.most_exits)
		gh_end("out of time", -1, NULL, 0);

	if (me->pid != gh.last_pid) {
		gh.last_pid = me->pid;
		gh.streak = 0;
	} else if (++gh.streak > PATIENCE) {
		gh.streak = 0;
		gh_put_behind(me);
		gh_look_again();
	}
	gh_deliver(regs);
}
