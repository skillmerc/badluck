// SPDX-License-Identifier: GPL-2.0
/*
 * Time and interrupts of a sealed machine.
 *
 * The clock is a counter that moves when the machine does something: a trip
 * into the kernel, a look at the clock. When nobody can run, it jumps to
 * whatever comes next. No interrupt from outside is delivered; the two that
 * Linux waits for, its timer and the end of a disk request, are handed to it
 * here, on the way to user space or in the idle loop, when the clock says so.
 */
#include <linux/hardirq.h>
#include <linux/interrupt.h>
#include <linux/processor.h>
#include <linux/ptrace.h>
#include <linux/virtio.h>
#include <linux/virtio_ring.h>
#include <asm/irq_regs.h>
#include "internal.h"

noinstr u64 gh_tsc(void)
{
	gh.now += GH_LOOK;
	return gh.now;
}

/* The same without what differs from boot to boot, for eyes outside Linux. */
u64 gh_ticks(void)
{
	return gh_tsc() - gh.base;
}

void gh_timer_at(u64 tsc)
{
	gh.timer = tsc;
}

/*
 * A disk request was handed over. The host needs an unknown time for it, so
 * the machine stands still until it is done. Only the news of it travels in
 * the machine's own time, and takes as long as the seed says.
 */
void gh_disk_submitted(struct virtqueue *vq)
{
	int i, free = -1;

	while (!gh_vq_drained(vq))
		cpu_relax();
	for (i = 0; i < GH_QUEUES; i++) {
		if (gh.disk[i].vq == vq)
			return;
		if (!gh.disk[i].vq && free < 0)
			free = i;
	}
	BUG_ON(free < 0);
	gh.disk[free].vq = vq;
	gh.disk[free].due = gh.now + GH_TRIP * (20 + gh_roll() % 200);
}

static int first_disk(void)
{
	int i, first = -1;

	for (i = 0; i < GH_QUEUES; i++)
		if (gh.disk[i].vq && (first < 0 || gh.disk[i].due < gh.disk[first].due))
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
		gh_timer_interrupt();
	irq_exit_rcu();
	set_irq_regs(old);
}

/* Hand Linux everything that is due. Interrupts are off. */
void gh_deliver(struct pt_regs *regs)
{
	if (gh.pause_end && gh.pause_end <= gh.now) {
		gh.pause_end = gh_next_pause_end();
		set_tsk_need_resched(current);
	}
	for (;;) {
		int d = first_disk();

		if (d >= 0 && gh.disk[d].due <= gh.now) {
			struct virtqueue *vq = gh.disk[d].vq;

			gh.disk[d].vq = NULL;
			interrupt(regs, vq);
		} else if (gh.timer && gh.timer <= gh.now) {
			gh.timer = 0;
			interrupt(regs, NULL);
		} else {
			return;
		}
	}
}

/* Nobody can run: go to the next moment at which somebody might. */
void gh_idle(void)
{
	static struct pt_regs in_kernel = { .cs = __KERNEL_CS };
	u64 next = gh.until + 1;
	int d = first_disk();

	if (gh_look_again())
		return;
	if (gh.timer)
		next = min(next, gh.timer);
	if (d >= 0)
		next = min(next, gh.disk[d].due);
	if (gh.pause_end)
		next = min(next, gh.pause_end);
	gh.now = max(gh.now, next);
	if (gh.now > gh.until)
		gh_end("out of time", -1, NULL, 0);
	gh_note(GH_IDLE, 0, next - gh.base, 0);
	gh_deliver(&in_kernel);
}
