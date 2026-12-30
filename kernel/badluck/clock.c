// SPDX-License-Identifier: GPL-2.0
/*
 * Time and interrupts of a sealed machine.
 *
 * The clock is a counter that moves when a program makes a trip into the
 * kernel. When nobody can run, it jumps to whatever comes next. No interrupt
 * from outside is delivered; the two that Linux waits for, its timer and the
 * end of a disk request, are handed to it here, on the way to user space or in
 * the idle loop, when the clock says so.
 */
#include <linux/hardirq.h>
#include <linux/interrupt.h>
#include <linux/processor.h>
#include <linux/ptrace.h>
#include <linux/virtio.h>
#include <linux/virtio_ring.h>
#include <asm/irq_regs.h>
#include "internal.h"

/*
 * How often Linux looks at the clock between two events depends on what it has
 * to do for itself, and that differs a little from host to host. So a look is
 * free, unless there are so many that somebody must be waiting for the clock.
 */
noinstr u64 bl_tsc(void)
{
	if (++bl.glances > BL_FREE)
		bl.now += BL_LOOK;
	return bl.now;
}

/* The same without what differs from boot to boot, for eyes outside Linux. */
u64 bl_ticks(void)
{
	return bl_tsc() - bl.base;
}

void bl_timer_at(u64 tsc)
{
	bl.timer = tsc;
}

/*
 * A disk request was handed over. The host needs an unknown time for it, so
 * the machine stands still until it is done. Only the news of it travels in
 * the machine's own time, and takes as long as the seed says.
 */
void bl_disk_submitted(struct virtqueue *vq)
{
	int i, free = -1;

	while (!bl_vq_drained(vq))
		cpu_relax();
	for (i = 0; i < BL_QUEUES; i++) {
		if (bl.disk[i].vq == vq)
			return;
		if (!bl.disk[i].vq && free < 0)
			free = i;
	}
	BUG_ON(free < 0);
	bl.disk[free].vq = vq;
	bl.disk[free].due = bl.now + BL_TRIP * (20 + bl_roll() % 200);
}

static int first_disk(void)
{
	int i, first = -1;

	for (i = 0; i < BL_QUEUES; i++)
		if (bl.disk[i].vq && (first < 0 || bl.disk[i].due < bl.disk[first].due))
			first = i;
	return first;
}

static void interrupt(struct pt_regs *regs, struct virtqueue *vq)
{
	struct pt_regs *old = set_irq_regs(regs);

	irq_enter_rcu();
	if (vq)
		vring_interrupt(0, vq);
	else
		bl_timer_interrupt();
	irq_exit_rcu();
	set_irq_regs(old);
}

/* Hand Linux everything that is due. Interrupts are off. */
void bl_deliver(struct pt_regs *regs)
{
	if (bl.pause_end && bl.pause_end <= bl.now) {
		bl.pause_end = bl_next_pause_end();
		set_tsk_need_resched(current);
	}
	for (;;) {
		int d = first_disk();

		if (d >= 0 && bl.disk[d].due <= bl.now) {
			struct virtqueue *vq = bl.disk[d].vq;

			bl.disk[d].vq = NULL;
			interrupt(regs, vq);
		} else if (bl.timer && bl.timer <= bl.now) {
			bl.timer = 0;
			interrupt(regs, NULL);
		} else {
			return;
		}
	}
}

/* Nobody can run: go to the next moment at which somebody might. */
void bl_idle(void)
{
	static struct pt_regs in_kernel = { .cs = __KERNEL_CS };
	u64 next = bl.until + 1;
	int d = first_disk();

	if (bl_look_again())
		return;
	if (bl.timer)
		next = min(next, bl.timer);
	if (d >= 0)
		next = min(next, bl.disk[d].due);
	if (bl.pause_end)
		next = min(next, bl.pause_end);
	bl.now = max(bl.now, next);
	if (bl.now > bl.until)
		bl_end("out of time", -1, NULL, 0);
	bl_note(BL_IDLE, 0, next - bl.base, 0);
	bl_deliver(&in_kernel);
}
