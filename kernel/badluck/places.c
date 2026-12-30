// SPDX-License-Identifier: GPL-2.0
/*
 * The places where programs meet.
 *
 * What one program does to another goes through a system call or through
 * memory that both see. Only there can an order matter, and a program has few
 * such places: some dozens of addresses, however long it runs. A run with
 * learn=1 finds them. It counts each return from a system call, and it keeps
 * shared memory closed to user space, so that every access faults, is counted,
 * and is let through by opening the page for a single instruction. Nothing
 * else is different: a run has the same trace with learn=1 and without.
 */
#include <linux/hash.h>
#include <linux/mm.h>
#include <linux/pgtable.h>
#include <linux/ptrace.h>
#include <linux/sched/signal.h>
#include <linux/sched/stat.h>
#include <linux/uaccess.h>
#include <asm/tlbflush.h>
#include "internal.h"

struct bl_place bl_places[BL_PLACES] __aligned(PAGE_SIZE);

/* Who was last at some 64 bytes of shared memory, to read and to write. */
static struct bl_visit {
	u64	line;
	struct bl_place *read;
	struct bl_place *wrote;
} visits[BL_VISITS];

static struct bl_place *find_place(u32 pid, u32 execs, u64 ip)
{
	u32 i, first = hash_64(ip ^ ((u64)pid << 48), ilog2(BL_PLACES));

	for (i = 0; i < BL_PLACES; i++) {
		struct bl_place *place = &bl_places[(first + i) % BL_PLACES];

		if (!place->seen || (place->pid == pid && place->execs == execs && place->ip == ip))
			return place;
	}
	return NULL;
}

/* The running task arrived at a place: a system call @nr, or -1 for memory. */
static struct bl_place *count(struct pt_regs *regs, int nr)
{
	struct bl_place *place = find_place(current->pid, current->self_exec_id, regs->ip);

	if (!place || !bl_arrives(&place->last, regs))
		return NULL;
	if (!place->seen++) {
		place->ip = regs->ip;
		place->pid = current->pid;
		place->execs = current->self_exec_id;
		place->nr = nr;
		strscpy(place->comm, current->comm, sizeof(place->comm));
		bl_find_spot(&place->spot, regs->ip);
	}
	return place;
}

/* The order of a call matters when another task could have run instead. */
void bl_count_call(struct pt_regs *regs, int nr)
{
	struct bl_place *place = count(regs, nr);

	if (place && nr_running() > 1)
		place->contested++;
}

static void meet(struct bl_place *here, struct bl_place *there)
{
	if (there && there->pid != here->pid) {
		here->contested++;
		there->contested++;
	}
}

/*
 * The order of an access to memory matters when another task was at the same
 * 64 bytes last, and one of the two wrote.
 */
static void count_access(struct pt_regs *regs, u64 address, bool writes)
{
	u64 line = address / 64;
	struct bl_visit *last = &visits[hash_64(line, ilog2(BL_VISITS))];
	struct bl_place *here = count(regs, -1);

	if (!here)
		return;
	if (last->line != line)
		*last = (struct bl_visit){ .line = line };
	meet(here, last->wrote);
	if (writes) {
		meet(here, last->read);
		last->wrote = here;
	} else {
		last->read = here;
	}
}

void bl_print_places(void)
{
	int i;

	for (i = 0; i < BL_PLACES; i++) {
		struct bl_place *place = &bl_places[i];

		if (place->seen)
			bl_print("@bl place %u.%u %llx %d %u %u %llx %s %s\n", place->pid, place->execs,
				 place->ip, place->nr, place->seen, place->contested,
				 place->spot.offset, place->spot.file, place->comm);
	}
	bl_print("@bl places end\n");
}

static pte_t *find_pte(struct mm_struct *mm, unsigned long address)
{
	unsigned int level;
	pte_t *pte = lookup_address_in_pgd(pgd_offset(mm, address), address, &level);

	return pte && level == PG_LEVEL_4K && (pte_val(*pte) & _PAGE_PRESENT) ? pte : NULL;
}

static void set_page_open(struct mm_struct *mm, unsigned long address, bool open)
{
	pte_t *pte = find_pte(mm, address);

	if (!pte)
		return;
	set_pte(pte, __pte(open ? pte_val(*pte) | _PAGE_USER :
				  pte_val(*pte) & ~(pteval_t)_PAGE_USER));
}

/* What Linux will map in @vma from now on. */
void bl_close_new_pages(struct vm_area_struct *vma)
{
	if (bl.learn && (vma->vm_flags & VM_SHARED))
		vma->vm_page_prot = __pgprot(pgprot_val(vma->vm_page_prot) & ~_PAGE_USER);
}

static void close_shared(struct mm_struct *mm)
{
	struct vm_area_struct *vma;
	unsigned long address;
	VMA_ITERATOR(vmi, mm, 0);

	for_each_vma(vmi, vma) {
		if (!(vma->vm_flags & VM_SHARED))
			continue;
		bl_close_new_pages(vma);
		for (address = vma->vm_start; address < vma->vm_end; address += PAGE_SIZE)
			set_page_open(mm, address, false);
	}
}

/* Only one task runs at a time, so the lists hold still while we look. */
void bl_learn(void)
{
	struct task_struct *p;

	memset(bl_places, 0, sizeof(bl_places));
	memset(visits, 0, sizeof(visits));
	for_each_process(p)
		if (p->mm)
			close_shared(p->mm);
	__flush_tlb_all();
}

/* A page fault in user space. True: the page was one that we had closed. */
bool bl_shared_fault(struct pt_regs *regs, unsigned long address, bool writes)
{
	struct bl_task *me = &current->bl;
	unsigned long *slot;
	pte_t *pte;

	if (!bl.learn)
		return false;
	pte = find_pte(current->mm, address);
	if (!pte || (pte_val(*pte) & _PAGE_USER))
		return false;
	if (!me->opened) {
		count_access(regs, PFN_PHYS(pte_pfn(*pte)) | (address & ~PAGE_MASK), writes);
		bl_step(regs);
	}
	/* an instruction may need some pages, a long string many in a row */
	slot = &me->open[me->opened++ % ARRAY_SIZE(me->open)];
	if (*slot)
		set_page_open(current->mm, *slot, false);
	*slot = address & PAGE_MASK;
	set_page_open(current->mm, address, true);
	flush_tlb_local();
	me->quiet = true;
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
			set_page_open(current->mm, me->open[i], false);
		me->open[i] = 0;
	}
	me->opened = 0;
	flush_tlb_local();
}
