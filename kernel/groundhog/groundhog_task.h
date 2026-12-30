/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_GROUNDHOG_TASK_H
#define _LINUX_GROUNDHOG_TASK_H

#include <linux/types.h>

/* What groundhog knows of a task, part of task_struct. */
struct gh_task {
	u32	prio;		/* the runnable task with the highest runs */
	bool	quiet;		/* this way out follows a trap of ours and is no event */
	bool	steps;		/* it does a single instruction and comes back */
	unsigned long wait_at;	/* where that ends; 0: the processor will stop */
	u32	opened;		/* shared pages opened for that instruction */
	unsigned long open[4];	/* the last of them */
};

#endif
