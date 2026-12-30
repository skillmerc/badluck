/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _BADLUCK_INTERNAL_H
#define _BADLUCK_INTERNAL_H

#include <linux/badluck.h>
#include <linux/pgtable.h>
#include <linux/sched.h>

#define BL_PAUSES	32
#define BL_QUEUES	8
#define BL_FREE		1000		/* looks at the clock that take no time */
#define BL_LOOK		50		/* ns that each one after them takes */
#define BL_TRIP		1000		/* ns that a trip into the kernel takes */
#define BL_LINE		4096
#define BL_LOG		(1 << 18)
#define BL_PLACES	(1 << 14)
#define BL_FRAMES	12
#define BL_STATES	8

/* priorities, high to low: the kernel's own threads, tasks, tasks that spin */
#define BL_TOP		(1U << 31)
#define BL_HIGH		(1U << 30)
#define BL_LOW		(1U << 29)

/* what an event was */
enum bl_kind { BL_ENTER, BL_EXIT, BL_IDLE, BL_PAUSE, BL_WAIT };

struct bl_entry {
	u64	time;
	u64	ip;
	u64	value;
	u32	pid;
	u16	kind;
	s16	nr;
	char	comm[TASK_COMM_LEN];
};

/* An address in a program, as the host can look it up. */
struct bl_spot {
	u64	offset;
	char	file[56];
};

/* Where a task is: the address it is at, and those it will return to. */
struct bl_stack {
	u32	depth;
	struct bl_spot frames[BL_FRAMES];
};

/* The last arrivals of a task at an address: see bl_arrives. */
struct bl_arrivals {
	u64	states[BL_STATES];
	u32	next;
};

/* An address at which a task meets others: see places.c. */
struct bl_place {
	u64	ip;
	u32	pid;
	u32	execs;		/* the task's self_exec_id: which program it runs */
	u16	code;		/* a sum of the code there */
	s32	nr;		/* the system call, -1 for memory */
	u32	seen;		/* how often the task arrived there */
	u32	contested;	/* and how often its order with others mattered */
	struct bl_arrivals last;
	char	comm[TASK_COMM_LEN];
	struct bl_spot spot;
};

/*
 * Hold task @pid, in the program that it is in after @execs calls of exec, for
 * @length when it arrives at @ip for the @first-th time. @code is the sum of the
 * code there. If @last is more than @first, then it is held at arrivals from the
 * one to the other, each if the toss of a coin says so. @pid 0 is for any task:
 * then everybody's arrivals are counted together.
 */
struct bl_pause {
	u64	ip;
	u64	length;
	u32	pid;
	u32	execs;
	u16	code;
	u32	first;
	u32	last;
	bool	known;		/* the task was in that program */
	struct bl_arrivals recent;
	u32	arrived;	/* how often so far */
	u32	held;		/* and how often it was held. Of the last time: */
	u32	who;
	u64	event;
	u64	time;
	bool	halfway;	/* it began in the middle of an instruction */
	char	comm[TASK_COMM_LEN];
	struct bl_stack stack;
};

/* A byte of a program that is INT3 for the moment. */
struct bl_trap {
	u8	*code;
	u8	was;
};

struct bl_state {
	/* the clock, in ns; the TSC is said to run at 1 GHz, so in cycles too */
	u64	now;
	u64	base;		/* what it was when Linux began to count */
	u32	glances;	/* how often Linux looked at it since the last event */
	u64	timer;		/* when Linux's timer is due, 0 for never */
	struct {
		struct virtqueue *vq;
		u64	due;
	} disk[BL_QUEUES];

	/* the run */
	bool	running;
	u64	seed;
	u64	dice;
	u64	began;
	u64	until;
	u64	exits;
	u64	most_exits;
	u64	stop;
	u64	hash;
	bool	hash_memory;
	u64	learn;		/* 0: no. Else find places, and look closely from then on */
	u64	learnt;		/* and up to then; 0: to the end */

	/* the order */
	u64	turns;		/* one in so many exits lets another task run; 0: none */
	struct bl_pause	pauses[BL_PAUSES];
	u32	npauses;
	struct bl_trap	traps[BL_PAUSES + 2];
	u32	ntraps;
	u64	pause_end;	/* when the next pause is over, 0 for never */
	bool	stepping;	/* the task in user space comes back after one instruction */
	bool	stepped;	/* and that is how it came */
	u32	low;

	/* programs that go round in a circle */
	struct task_struct *followed;	/* does it? */
	struct bl_circle path;
	u32	looks;		/* how often the timer rang since the last event */
	u64	wound;		/* when it was set, in the real TSC */
	bool	anybody_waits;
	bool	moved;		/* one of them did something since it was held before */
	u64	looked;		/* the last event when they last looked */

	u64	logged;
	char	line[BL_LINE];
	char	out[BL_LINE];
	struct bl_stack stack;
} __aligned(PAGE_SIZE);

extern struct bl_state bl;
extern struct bl_entry bl_log[BL_LOG];
extern struct bl_place bl_places[BL_PLACES];

static __always_inline u64 bl_mix(u64 h, u64 v)
{
	h = (h ^ v) * 0x9e3779b97f4a7c15ULL;
	return h ^ (h >> 32);
}

/* The next of a row of numbers that follows from the seed. */
static inline u64 bl_roll(void)
{
	return bl_mix(++bl.dice, bl.seed);
}

/* Every event goes into the hash of the run, and into the log. */
static __always_inline void bl_note(enum bl_kind kind, u64 ip, u64 value, s16 nr)
{
	struct bl_entry *e = &bl_log[bl.logged++ % BL_LOG];

	bl.glances = 0;
	e->time = bl.now - bl.began;
	e->ip = ip;
	e->value = value;
	e->pid = current->pid;
	e->kind = kind;
	e->nr = nr;
	memcpy(e->comm, current->comm, sizeof(e->comm));
	bl.hash = bl_mix(bl.hash, e->time);
	bl.hash = bl_mix(bl.hash, ip);
	bl.hash = bl_mix(bl.hash, value);
	bl.hash = bl_mix(bl.hash, ((u64)e->pid << 32) | (kind << 16) | (u16)nr);
}

/* Which interrupts get in: none, or the one that circles.c needs. */
#define BL_NONE		15UL
#define BL_ONLY_OURS	14UL

static __always_inline void bl_mask(unsigned long priority)
{
	asm volatile("mov %0, %%cr8" : : "r" (priority));
}

/* circles.c */
u64 bl_registers(const struct pt_regs *regs);
void bl_begin_to_look(void);
void bl_wind_up(void);
void bl_follow(struct pt_regs *regs);
void bl_came_round(struct pt_regs *regs);
bool bl_look_again(void);

/* clock.c */
void bl_deliver(struct pt_regs *regs);

/* halves.c */
bool bl_first_half(struct pt_regs *regs);
void bl_second_half(void);

/* instructions.c */
struct insn;
bool bl_read_instruction(struct insn *insn, struct pt_regs *regs);
unsigned long bl_after(struct insn *insn, struct pt_regs *regs);
int bl_updates(struct insn *insn);

/* order.c */
void bl_order_begin(void);

/* pauses.c */
u16 bl_sum_code(unsigned long ip);
void bl_note_stack(struct bl_stack *stack, const struct pt_regs *regs);
void bl_print_stack(const struct bl_stack *stack);
bool bl_open_vdso(void);
bool bl_arrives(struct bl_arrivals *last, const struct pt_regs *regs);
bool bl_find_spot(struct bl_spot *spot, unsigned long ip);
u64 bl_next_pause_end(void);
void bl_step(struct pt_regs *regs);
void bl_print_pauses(void);

/* places.c */
void bl_forget_places(void);
void bl_count_call(struct pt_regs *regs, int nr);
void bl_count_access(struct pt_regs *regs, u64 address, bool writes);
void bl_print_places(void);

/* processor.c */
bool bl_processor_will_do(void);

/* watch.c */
void bl_watch(void);
void bl_watch_threads(struct mm_struct *mm);
void bl_change_guest(void);
void bl_close_again(void);
pte_t *bl_next_page(struct mm_struct *mm, unsigned long *address, unsigned long end);

/* memory.c */
u64 bl_hash_memory(void);
u64 bl_hash_writable(void);
void bl_print_memory(u64 first, u64 last, u64 each);
void bl_print_page(u64 pfn);

/* wire.c */
void bl_hush_wire(void);
void bl_print(const char *fmt, ...) __printf(1, 2);
void bl_write(const char *text, size_t len);
char *bl_read_line(void);

/* core.c */
void bl_end(const char *why, int status, const char *text, size_t len);
void bl_stopped(struct pt_regs *regs);

#endif
