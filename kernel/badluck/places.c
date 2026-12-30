// SPDX-License-Identifier: GPL-2.0
/*
 * The places where tasks meet.
 *
 * What one task does to another goes through a system call or through memory
 * that both can reach. Only there can an order matter, and a program has few
 * such places: some dozens of addresses, however long it runs. A run that is
 * to learn finds them. It counts each return from a system call, and each
 * access to such memory, which watch.c tells it of.
 */
#include <linux/hash.h>
#include <linux/ptrace.h>
#include <linux/sched/stat.h>
#include "internal.h"

#define PROBES 64	/* after so many places that are taken, one is not counted */

struct bl_place bl_places[BL_PLACES] __aligned(PAGE_SIZE);

/* Where a task was last at some word of memory, and where another one was. */
struct bl_pair {
	struct bl_place *last;
	struct bl_place *other;
};

static struct bl_visit {
	u64	word;
	struct bl_pair read;
	struct bl_pair wrote;
} visits[1 << 18];

static struct bl_place *find_place(u32 pid, u32 execs, u64 ip)
{
	u32 i, first = hash_64(ip ^ ((u64)pid << 48), ilog2(BL_PLACES));

	for (i = 0; i < PROBES; i++) {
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
		return place;
	if (!place->seen++) {
		place->ip = regs->ip;
		place->pid = current->pid;
		place->execs = current->self_exec_id;
		place->code = bl_sum_code(regs->ip);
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

static void meet(struct bl_place *here, const struct bl_pair *they)
{
	struct bl_place *there = they->last;

	if (there && there->pid == here->pid)
		there = they->other;
	if (there) {
		here->contested++;
		there->contested++;
	}
}

static void remember(struct bl_place *here, struct bl_pair *they)
{
	if (they->last && they->last->pid != here->pid)
		they->other = they->last;
	they->last = here;
}

/*
 * The order of an access to memory matters when another task was there too, and
 * one of the two wrote. That still holds when this task has written since: the
 * other one might have come in between.
 */
void bl_count_access(struct pt_regs *regs, u64 address, bool writes)
{
	u64 word = address / sizeof(u64);
	struct bl_visit *visit = &visits[hash_64(word, ilog2(ARRAY_SIZE(visits)))];
	struct bl_place *here = count(regs, -1);

	if (!here)
		return;
	if (visit->word != word)
		*visit = (struct bl_visit){ .word = word };
	meet(here, &visit->wrote);
	if (writes)
		meet(here, &visit->read);
	remember(here, writes ? &visit->wrote : &visit->read);
}

void bl_forget_places(void)
{
	memset(bl_places, 0, sizeof(bl_places));
	memset(visits, 0, sizeof(visits));
}

void bl_print_places(void)
{
	int i;

	for (i = 0; i < BL_PLACES; i++) {
		struct bl_place *place = &bl_places[i];

		if (place->contested)
			bl_print("@bl place %u.%u %llx %04x %d %u %u %llx %s %s\n", place->pid,
				 place->execs, place->ip, place->code, place->nr, place->seen,
				 place->contested, place->spot.offset, place->spot.file, place->comm);
	}
	bl_print("@bl places end learnt=%llu\n", bl.learnt);
}
