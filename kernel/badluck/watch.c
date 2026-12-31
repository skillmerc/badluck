// SPDX-License-Identifier: GPL-2.0
/*
 * Memory that more than one task can reach, in a run that is to learn.
 *
 * It is kept closed to user space, so that every access to it faults and is
 * counted (places.c). Then the page is opened for this one instruction. That
 * is slow, and most memory of a program with threads only ever serves one of
 * them. So a page that only one task ever came to, and that many times, stays
 * open until another task runs. And only so many accesses are watched closely,
 * from a moment on that the host names (learn=<ns>). Before and after it a page
 * stays open at once: then we only see who comes to it first after another task
 * ran. In a long run even that adds up, so it has an end too. From there on a
 * page is opened for good.
 *
 * None of this is an event or takes any of the machine's time: a run has the
 * same trace with it and without.
 */
#include <linux/mm.h>
#include <linux/pgtable.h>
#include <linux/ptrace.h>
#include <linux/sched/signal.h>
#include <asm/tlbflush.h>
#include "internal.h"

#define CLOSELY		(1 << 20)	/* so many accesses are watched closely */
#define LOOSELY		(1 << 18)	/* so many first ones before that, and after it */
#define MANY		(1 << 12)	/* times */

/* Who came to a page, and how many times. */
static struct bl_guest {
	u32	pid;
	u32	times;
	bool	others;
} guests[1 << 16];

/* The pages that stay open to a task. */
static struct {
	struct task_struct *task;
	u32	count;
	unsigned long pages[1 << 12];
} kept;

static u32 watched;	/* closely */
static u32 glimpsed;	/* before that, or after it */
static bool early;	/* it is still before that */

/*
 * All threads of a process can reach what it can write. Code is left out: it
 * would fault at every step, and who runs it does not change it.
 */
static bool is_watched(struct mm_struct *mm, unsigned long flags)
{
	if (flags & VM_EXEC)
		return false;
	return (flags & VM_SHARED) || ((flags & VM_WRITE) && atomic_read(&mm->mm_users) > 1);
}

/* Shall what the running task maps like this be closed from the beginning? */
bool bl_closes(unsigned long flags)
{
	return bl.learn && current->mm && is_watched(current->mm, flags);
}

/* The first page from @address on, and before @end, that is there. */
pte_t *bl_next_page(struct mm_struct *mm, unsigned long *address, unsigned long end)
{
	while (*address < end) {
		unsigned int level;
		pte_t *pte = lookup_address_in_pgd(pgd_offset(mm, *address), *address, &level);

		if (pte && level == PG_LEVEL_4K && (pte_val(*pte) & _PAGE_PRESENT))
			return pte;
		*address = (*address | ~page_level_mask(level)) + 1;
	}
	return NULL;
}

static void set_open(pte_t *pte, bool open)
{
	if (pte)
		set_pte(pte, __pte(open ? pte_val(*pte) | _PAGE_USER :
					  pte_val(*pte) & ~(pteval_t)_PAGE_USER));
}

static pte_t *page_at(struct mm_struct *mm, unsigned long address)
{
	return bl_next_page(mm, &address, address + 1);
}

/* The same for a page of the running task, that its processor may remember. */
static void set_open_now(unsigned long address, bool open)
{
	set_open(page_at(current->mm, address), open);
	flush_tlb_one_user(address);
}

static void close_memory(struct mm_struct *mm)
{
	struct vm_area_struct *vma;
	VMA_ITERATOR(vmi, mm, 0);

	for_each_vma(vmi, vma) {
		unsigned long address = vma->vm_start;
		pte_t *pte;

		if (!is_watched(mm, vma->vm_flags))
			continue;
		vma->vm_page_prot = __pgprot(pgprot_val(vma->vm_page_prot) & ~_PAGE_USER);
		for (; (pte = bl_next_page(mm, &address, vma->vm_end)); address += PAGE_SIZE)
			set_open(pte, false);
	}
	flush_tlb_local();
}

/* Only one task runs at a time, so all lists hold still. */
static void close_all(void)
{
	struct task_struct *p;

	for_each_process(p)
		if (p->mm)
			close_memory(p->mm);
}

void bl_watch(void)
{
	bl_forget_places();
	memset(guests, 0, sizeof(guests));
	watched = 0;
	glimpsed = 0;
	early = true;
	bl.learnt = 0;
	close_all();
}

/* A process has a second thread now. */
void bl_watch_threads(struct mm_struct *mm)
{
	if (bl.learn && atomic_read(&mm->mm_users) == 2)
		close_memory(mm);
}

static void close_kept(void)
{
	while (kept.count)
		set_open(page_at(kept.task->mm, kept.pages[--kept.count]), false);
	flush_tlb_local();
}

/*
 * The running task is on its way to user space. Is it another than last time?
 * And is it time to watch closely?
 */
void bl_change_guest(void)
{
	if (kept.count && kept.task != current)
		close_kept();
	if (bl.learn && early && bl.now - bl.began >= bl.learn) {
		early = false;
		if (glimpsed >= LOOSELY)
			close_all();
		glimpsed = 0;
	}
}

/* The running task leaves its memory, which others may still use. */
void bl_leave_memory(void)
{
	if (kept.count && kept.task == current)
		close_kept();
}

/* Shall this page stay open to the running task? */
static bool may_stay(u64 pfn)
{
	struct bl_guest *guest = &guests[pfn % ARRAY_SIZE(guests)];

	if (++watched == CLOSELY)
		bl.learnt = bl.now - bl.began;
	if (!guest->pid)
		guest->pid = current->pid;
	else if (guest->pid != current->pid)
		guest->others = true;
	return ++guest->times > MANY && !guest->others;
}

/* Until the running task is done with its next instruction. */
static void open_once(unsigned long address)
{
	struct bl_task *me = &current->bl;
	/* an instruction may need some pages, a long string many in a row */
	unsigned long *slot = &me->open[me->opened++ % ARRAY_SIZE(me->open)];

	if (*slot)
		set_open_now(*slot, false);
	*slot = address & PAGE_MASK;
}

static void keep_open(unsigned long address)
{
	if (kept.count == ARRAY_SIZE(kept.pages))
		close_kept();
	kept.task = current;
	kept.pages[kept.count++] = address & PAGE_MASK;
}

/* A page fault in user space. True: the page was one that we had closed. */
bool bl_was_closed(struct pt_regs *regs, unsigned long address, bool writes)
{
	struct vm_area_struct *vma;
	pte_t *pte;
	u64 pfn;

	if (!bl.learn)
		return false;
	pte = page_at(current->mm, address);
	if (!pte || (pte_val(*pte) & _PAGE_USER))
		return false;
	current->bl.quiet = true;
	vma = vma_lookup(current->mm, address);
	/* a process that has lost its other threads gets its memory back */
	if (vma && is_watched(current->mm, vma->vm_flags)) {
		pfn = pte_pfn(*pte);
		bl_count_access(regs, PFN_PHYS(pfn) | offset_in_page(address), writes);
		if (early || bl.learnt) {
			if (glimpsed++ < LOOSELY)
				keep_open(address);
		} else if (may_stay(pfn)) {
			keep_open(address);
		} else {
			open_once(address);
			bl_step(regs);
		}
	}
	set_open_now(address, true);
	return true;
}

/* The instruction that was let through is done. */
void bl_close_again(void)
{
	struct bl_task *me = &current->bl;
	int i;

	if (!me->opened)
		return;
	for (i = 0; i < ARRAY_SIZE(me->open); i++) {
		if (me->open[i])
			set_open_now(me->open[i], false);
		me->open[i] = 0;
	}
	me->opened = 0;
}
