/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_GROUNDHOG_TASK_H
#define _LINUX_GROUNDHOG_TASK_H

#include <linux/types.h>

/* What tells whether a program goes round in a circle: circles.c. */
struct gh_circle {
	u32	steps;
	u32	back;		/* how often it was back at the mark */
	u64	mark;		/* its registers at a former step */
	u64	memory;		/* and its memory when it was back there */
	u64	lowest;		/* the lowest address on its way since */
	u64	lowest_state;	/* and its registers there */
};

/* What groundhog knows of a task, part of task_struct. */
struct gh_task {
	u32	prio;		/* the runnable task with the highest runs */
	bool	quiet;		/* this way out follows a trap of ours and is no event */
	bool	steps;		/* it does a single instruction and comes back */
	unsigned long wait_at;	/* where that ends; 0: the processor will stop */
	u32	opened;		/* shared pages opened for that instruction */
	unsigned long open[4];	/* the last of them */
	bool	waits;		/* it goes round in a circle and is held */
	unsigned long circle;	/* where on its way that is; 0: it never did */
	u32	circle_execs;	/* in which of its programs */
	u64	held_like;	/* its registers and memory when it was held */
	u64	passed;		/* the last event when it last came by there */
	struct gh_circle passes; /* since that event */
};

#endif
