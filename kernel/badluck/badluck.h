/* SPDX-License-Identifier: GPL-2.0 */
/*
 * What the rest of the kernel knows of badluck. Every hook is behind
 * bl_sealed, so an unsealed machine runs as Linux always does.
 */
#ifndef _LINUX_BADLUCK_H
#define _LINUX_BADLUCK_H

#include <linux/types.h>

struct pt_regs;
struct seq_file;
struct task_struct;
struct virtqueue;

extern int bl_sealed;

/* clock.c: time, the timer and the disk */
u64 bl_tsc(void);
u64 bl_ticks(void);
void bl_timer_at(u64 tsc);
void bl_disk_submitted(struct virtqueue *vq);
void bl_idle(void);

/* kernel/pid.c: the numbers of the threads that a sealed machine's kernel starts for itself */
#define BL_KERNEL_PID	30000

/* kernel/fork.c and exit.c: programs are told how many tasks there are, but not of the kernel's own */
#ifdef CONFIG_BADLUCK
#define bl_counts(p)	(!((p)->flags & PF_KTHREAD))
#else
#define bl_counts(p)	true
#endif

/* order.c: which task runs */
void bl_enter(struct pt_regs *regs, long nr);
void bl_exit(struct pt_regs *regs);
void bl_new_task(struct task_struct *p);
void bl_put_behind(struct task_struct *p);

/* pauses.c: where a task is held, and for how long */
void bl_arm(void);
void bl_disarm(void);
bool bl_trapped(struct pt_regs *regs);
bool bl_stepped(struct pt_regs *regs);
bool bl_is_paused(const struct task_struct *p);

/* watch.c: memory where tasks meet */
bool bl_closes(unsigned long vm_flags);
bool bl_was_closed(struct pt_regs *regs, unsigned long address, bool writes);
void bl_leave_memory(void);

/* processor.c: what a program may ask the processor itself */
bool bl_fixup_gp(struct pt_regs *regs);
void bl_show_cpuinfo(struct seq_file *m);
u32 bl_hwcap(void);

/* given to badluck by the code it needs them from */
void bl_timer_interrupt(void);			/* arch/x86/kernel/apic/apic.c */
bool bl_vq_drained(struct virtqueue *vq);	/* drivers/virtio/virtio_ring.c */
void bl_seed_random(u64 seed);			/* drivers/char/random.c */
void bl_forget_idle_time(void);			/* kernel/time/tick-sched.c */
void bl_even_out_workers(void);			/* kernel/workqueue.c */

#endif
