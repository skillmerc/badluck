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
#include <linux/stringhash.h>
#include <linux/sched/stat.h>
#include "internal.h"

#define PROBES		64	/* after so many places that are taken, one is not counted */
#define NAMES		(1 << 9)
#define VISITS		(1 << 20)

/* An address at which a task meets others. */
struct bl_place {
	u64	ip;
	u64	offset;		/* of the address in ... */
	u16	file;		/* ... this file, a number in names[] */
	u16	comm;		/* another one: the program */
	u16	code;		/* a sum of the code there */
	s16	nr;		/* the system call, -1 for memory */
	u32	pid;
	u32	execs;		/* the task's self_exec_id: which program it runs */
	u32	seen;		/* how often the task arrived there */
	u32	contested;	/* and how often its order with others mattered */
	struct bl_arrivals last;
};

static struct bl_place places[BL_PLACES];
static char names[NAMES][sizeof_field(struct bl_spot, file)];
static u32 lost;	/* accesses at places for which there was no room */

/* Where a task was last at some word of memory, and where another one was. Numbers in places[], 0 for none. */
struct bl_pair {
	u32	last;
	u32	other;
};

static struct bl_visit {
	u32	word;
	struct bl_pair read;
	struct bl_pair wrote;
} visits[VISITS];

static u16 name(const char *text)
{
	u32 i, first = full_name_hash(NULL, text, strlen(text));

	for (i = 0; i < NAMES; i++) {
		char *here = names[(first + i) % NAMES];

		if (!*here)
			strscpy(here, text, sizeof(names[0]));
		if (!strcmp(here, text))
			return (first + i) % NAMES;
	}
	return 0;
}

static struct bl_place *find_place(u32 pid, u32 execs, u64 ip)
{
	u32 i, first = hash_64(ip ^ ((u64)pid << 48), ilog2(BL_PLACES));

	for (i = 0; i < PROBES; i++) {
		struct bl_place *place = &places[(first + i) % BL_PLACES];

		if (place == places)
			continue;
		if (!place->seen || (place->pid == pid && place->execs == execs && place->ip == ip))
			return place;
	}
	lost++;
	return NULL;
}

/* The running task arrived at a place: a system call @nr, or -1 for memory. */
static struct bl_place *count(struct pt_regs *regs, int nr)
{
	struct bl_place *place = find_place(current->pid, current->self_exec_id, regs->ip);
	static struct bl_spot spot;

	if (!place || !bl_arrives(&place->last, regs))
		return place;
	if (!place->seen++) {
		place->ip = regs->ip;
		place->pid = current->pid;
		place->execs = current->self_exec_id;
		place->code = bl_sum_code(regs->ip);
		place->nr = nr;
		place->comm = name(current->comm);
		bl_find_spot(&spot, regs->ip);
		place->offset = spot.offset;
		place->file = name(spot.file);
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
	u32 there = they->last;

	if (there && places[there].pid == here->pid)
		there = they->other;
	if (there) {
		here->contested++;
		places[there].contested++;
	}
}

static void remember(struct bl_place *here, struct bl_pair *they)
{
	if (they->last && places[they->last].pid != here->pid)
		they->other = they->last;
	they->last = here - places;
}

/*
 * The order of an access to memory matters when another task was there too, and
 * one of the two wrote. That still holds when this task has written since: the
 * other one might have come in between.
 */
void bl_count_access(struct pt_regs *regs, u64 address, bool writes)
{
	u32 word = address / sizeof(u64);
	struct bl_visit *visit = &visits[hash_32(word, ilog2(VISITS))];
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
	memset(places, 0, sizeof(places));
	memset(visits, 0, sizeof(visits));
	memset(names, 0, sizeof(names));
	lost = 0;
}

/* Those where the order mattered, or @all */
void bl_print_places(bool all)
{
	u32 i, used = 0;

	for (i = 0; i < BL_PLACES; i++) {
		struct bl_place *place = &places[i];

		used += !!place->seen;
		if (place->contested || (all && place->seen))
			bl_print("@bl place %u.%u %llx %04x %d %u %u %llx %s %s\n", place->pid,
				 place->execs, place->ip, place->code, place->nr, place->seen,
				 place->contested, place->offset, names[place->file], names[place->comm]);
	}
	bl_print("@bl places end used=%u lost=%u learnt=%llu\n", used, lost, bl.learnt);
}
