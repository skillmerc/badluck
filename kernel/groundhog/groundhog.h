/* SPDX-License-Identifier: GPL-2.0 */
/*
 * What the rest of the kernel knows of groundhog. Every hook is behind
 * gh_sealed, so an unsealed machine runs as Linux always does.
 */
#ifndef _LINUX_GROUNDHOG_H
#define _LINUX_GROUNDHOG_H

#include <linux/types.h>

struct pt_regs;
struct seq_file;
struct task_struct;
struct virtqueue;
struct vm_area_struct;

extern int gh_sealed;

/* clock.c: time, the timer and the disk */
u64 gh_tsc(void);
u64 gh_ticks(void);
void gh_timer_at(u64 tsc);
void gh_disk_submitted(struct virtqueue *vq);
void gh_idle(void);

/* order.c: which task runs */
void gh_enter(struct pt_regs *regs, long nr);
void gh_exit(struct pt_regs *regs);
void gh_new_task(struct task_struct *p);
void gh_put_behind(struct task_struct *p);

/* pauses.c: where a task is held, and for how long */
void gh_arm(void);
void gh_disarm(void);
bool gh_trapped(struct pt_regs *regs);
bool gh_stepped(struct pt_regs *regs);
bool gh_is_paused(const struct task_struct *p);

/* places.c: where a task meets others */
bool gh_shared_fault(struct pt_regs *regs, unsigned long address);
void gh_close_new_pages(struct vm_area_struct *vma);

/* processor.c: what a program may ask the processor itself */
bool gh_fixup_gp(struct pt_regs *regs);
void gh_show_cpuinfo(struct seq_file *m);
u32 gh_hwcap(void);

/* given to groundhog by the code it needs them from */
void gh_timer_interrupt(void);			/* arch/x86/kernel/apic/apic.c */
bool gh_vq_drained(struct virtqueue *vq);	/* drivers/virtio/virtio_ring.c */
void gh_seed_random(u64 seed);			/* drivers/char/random.c */
void gh_forget_idle_time(void);			/* kernel/time/tick-sched.c */

#endif
