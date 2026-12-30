/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_BADLUCK_TASK_H
#define _LINUX_BADLUCK_TASK_H

#include <linux/types.h>

/* What tells whether a program goes round in a circle: circles.c. */
struct bl_circle {
	u32	steps;
	u32	back;		/* how often it was back at the mark */
	u64	mark;		/* its registers at a former step */
	u64	memory;		/* and its memory when it was back there */
	u64	lowest;		/* the lowest address on its way since */
	u64	lowest_state;	/* and its registers there */
	bool	found;		/* it does, and will be held there */
};

/* An instruction that a task was paused in the middle of: halves.c. */
struct bl_half {
	u32	size;		/* 0: none */
	u8	read[8];	/* the bytes of memory that it works with */
	void __user *address;	/* where they are */
};

/* What badluck knows of a task, part of task_struct. */
struct bl_task {
	u32	prio;		/* the runnable task with the highest runs */
	u32	streak;		/* how often it went on while others could run */
	u64	held_until;	/* the end of its pause */
	bool	quiet;		/* this way out follows a trap of ours and is no event */
	bool	steps;		/* it does a single instruction and comes back */
	unsigned long step_from; /* where that is */
	unsigned long step_to;	/* where the next one is; 0: the processor has to tell */
	u32	opened;		/* pages opened for that instruction */
	unsigned long open[4];	/* the last of them */
	struct bl_half half;
	bool	waits;		/* it goes round in a circle and is held */
	unsigned long circle;	/* where on its way that is; 0: it never did */
	u32	circle_execs;	/* in which of its programs */
	u64	held_like;	/* its registers and memory when it was held */
	u64	passed;		/* the last event when it last came by there */
	struct bl_circle passes; /* since that event */
};

#endif
