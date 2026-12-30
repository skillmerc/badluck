// SPDX-License-Identifier: GPL-2.0
/*
 * One number for all of the machine's memory. Three things are left out: our
 * own state (a log is no part of the machine), what the last trap left on the
 * stack that traps begin on, and the accessed and dirty bits of page tables,
 * which the processor may set ahead of time as it likes.
 */
#include <linux/memblock.h>
#include <linux/mm.h>
#include <linux/page-flags.h>
#include <asm/cpu_entry_area.h>
#include "internal.h"

#define SET_BY_PROCESSOR (_PAGE_ACCESSED | _PAGE_DIRTY)

static bool within(u64 pfn, const void *from, const void *to)
{
	return pfn >= PFN_DOWN(__pa_symbol(from)) && pfn < PFN_UP(__pa_symbol(to));
}

static bool counts(u64 pfn)
{
	return pfn_valid(pfn) && page_is_ram(pfn) &&
	       !within(pfn, &gh, &gh + 1) && !within(pfn, gh_log, gh_log + GH_LOG) &&
	       !within(pfn, gh_places, gh_places + GH_PLACES);
}

static u64 hash_page(u64 pfn)
{
	const u64 *words = __va(PFN_PHYS(pfn));
	u64 mask = PageTable(pfn_to_page(pfn)) ? ~(u64)SET_BY_PROCESSOR : ~0ULL;
	u64 a = pfn, b = 1, c = 2, d = 3;
	int i;

	for (i = 0; i < PAGE_SIZE / sizeof(u64); i += 4) {
		a = gh_mix(a, words[i] & mask);
		b = gh_mix(b, words[i + 1] & mask);
		c = gh_mix(c, words[i + 2] & mask);
		d = gh_mix(d, words[i + 3] & mask);
	}
	return gh_mix(gh_mix(a, b), gh_mix(c, d));
}

u64 gh_hash_memory(void)
{
	u64 pfn, hash = 0;

	memset((void *)__this_cpu_ist_bottom_va(DB), 0, EXCEPTION_STKSZ);
	for (pfn = 0; pfn < max_pfn; pfn++)
		if (counts(pfn))
			hash = gh_mix(hash, hash_page(pfn));
	return hash;
}

/* One number for all the memory that the running task can write. */
u64 gh_hash_writable(void)
{
	struct vm_area_struct *vma;
	u64 hash = 0;
	VMA_ITERATOR(vmi, current->mm, 0);

	for_each_vma(vmi, vma) {
		unsigned long address = vma->vm_start;

		while ((vma->vm_flags & VM_WRITE) && address < vma->vm_end) {
			pgd_t *pgd = pgd_offset(current->mm, address);
			unsigned int level;
			pte_t *pte = lookup_address_in_pgd(pgd, address, &level);

			if (pte && level == PG_LEVEL_4K && pte_present(*pte) &&
			    pfn_valid(pte_pfn(*pte)))
				hash = gh_mix(hash, hash_page(pte_pfn(*pte)));
			address = (address | ~page_level_mask(level)) + 1;
		}
	}
	return hash;
}

/* For finding out where two runs differ: a hash for every @each pages. */
void gh_print_memory(u64 first, u64 last, u64 each)
{
	u64 pfn, hash = 0;

	for (pfn = first; pfn < min_t(u64, last, max_pfn); pfn++) {
		if (counts(pfn))
			hash = gh_mix(hash, hash_page(pfn));
		if ((pfn + 1) % each == 0) {
			gh_print("@gh mem %llx %016llx\n", pfn + 1 - each, hash);
			hash = 0;
		}
	}
	gh_print("@gh mem end\n");
}

void gh_print_page(u64 pfn)
{
	const u64 *words = __va(PFN_PHYS(pfn));
	struct page *page = pfn_to_page(pfn);
	int i;

	gh_print("@gh page %llx flags %lx type %x table %d slab %d\n", pfn, page->flags.f,
		 page->page_type, PageTable(page), PageSlab(page));
	for (i = 0; i < PAGE_SIZE / sizeof(u64); i += 8)
		gh_print("@gh %03x %016llx %016llx %016llx %016llx %016llx %016llx %016llx %016llx\n",
			 i * 8, words[i], words[i + 1], words[i + 2], words[i + 3],
			 words[i + 4], words[i + 5], words[i + 6], words[i + 7]);
	gh_print("@gh page end\n");
}
