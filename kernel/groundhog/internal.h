/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _GROUNDHOG_INTERNAL_H
#define _GROUNDHOG_INTERNAL_H

#include <linux/groundhog.h>
#include <linux/sched.h>

#define GH_PAUSES	32
#define GH_QUEUES	8
#define GH_LOOK		50		/* ns that a look at the clock takes */
#define GH_TRIP		1000		/* ns that a trip into the kernel takes */
#define GH_LINE		4096
#define GH_LOG		(1 << 18)
#define GH_PLACES	(1 << 12)
#define GH_FRAMES	12
#define GH_STATES	8

/* priorities, high to low: the kernel's own threads, tasks, tasks that spin */
#define GH_TOP		(1U << 31)
#define GH_HIGH		(1U << 30)
#define GH_LOW		(1U << 29)

/* what an event was */
enum gh_kind { GH_ENTER, GH_EXIT, GH_IDLE, GH_PAUSE, GH_WAIT };

struct gh_entry {
	u64	time;
	u64	ip;
	u64	value;
	u32	pid;
	u16	kind;
	s16	nr;
	char	comm[TASK_COMM_LEN];
};

/* An address in a program, as the host can look it up. */
struct gh_spot {
	u64	offset;
	char	file[56];
};

/* Where a task is: the address it is at, and those it will return to. */
struct gh_stack {
	u32	depth;
	struct gh_spot frames[GH_FRAMES];
};

/* The last arrivals of a task at an address: see gh_arrives. */
struct gh_arrivals {
	u64	states[GH_STATES];
	u32	next;
};

/* An address at which a task meets others: see places.c. */
struct gh_place {
	u64	ip;
	u32	pid;
	u32	execs;		/* the task's self_exec_id: which program it runs */
	s32	nr;		/* the system call, -1 for shared memory */
	u32	seen;		/* how often the task arrived there */
	u32	contested;	/* and how often another could have run instead */
	struct gh_arrivals last;
	char	comm[TASK_COMM_LEN];
	struct gh_spot spot;
};

/*
 * Hold task @pid, in the program that it is in after @execs calls of exec, for
 * @length when it arrives at @ip for the @togo-th time.
 */
struct gh_pause {
	u64	ip;
	u64	length;
	u32	pid;
	u32	execs;
	struct gh_arrivals last;
	u32	togo;		/* 0 once it has begun, and then: */
	u64	event;
	u64	time;
	u64	over;
	char	comm[TASK_COMM_LEN];
	struct gh_stack stack;
};

/* A byte of a program that is INT3 for the moment. */
struct gh_trap {
	u8	*code;
	u8	was;
};

struct gh_state {
	/* the clock, in ns; the TSC is said to run at 1 GHz, so in cycles too */
	u64	now;
	u64	base;		/* what it was when Linux began to count */
	u64	timer;		/* when Linux's timer is due, 0 for never */
	struct {
		struct virtqueue *vq;
		u64	due;
	} disk[GH_QUEUES];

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
	bool	learn;

	/* the order */
	struct gh_pause	pauses[GH_PAUSES];
	u32	npauses;
	struct gh_trap	traps[GH_PAUSES];
	u32	ntraps;
	u64	pause_end;	/* when the next pause is over, 0 for never */
	bool	stepping;	/* the task in user space comes back after one instruction */
	bool	stepped;	/* and that is how it came */
	u32	low;
	u32	last_pid;
	u64	streak;

	/* programs that go round in a circle */
	struct task_struct *followed;	/* does it? */
	struct gh_circle path;
	bool	found;		/* it does, and will be held at its lowest point */
	u32	looks;		/* how often the timer rang since the last event */
	u64	wound;		/* when it was set, in the real TSC */
	bool	anybody_waits;
	bool	moved;		/* one of them did something since it was held before */
	u64	looked;		/* the last event when they last looked */

	u64	logged;
	char	line[GH_LINE];
	char	out[GH_LINE];
	struct gh_stack stack;
} __aligned(PAGE_SIZE);

extern struct gh_state gh;
extern struct gh_entry gh_log[GH_LOG];
extern struct gh_place gh_places[GH_PLACES];

static __always_inline u64 gh_mix(u64 h, u64 v)
{
	h = (h ^ v) * 0x9e3779b97f4a7c15ULL;
	return h ^ (h >> 32);
}

/* The next of a row of numbers that follows from the seed. */
static inline u64 gh_roll(void)
{
	return gh_mix(++gh.dice, gh.seed);
}

/* Every event goes into the hash of the run, and into the log. */
static __always_inline void gh_note(enum gh_kind kind, u64 ip, u64 value, s16 nr)
{
	struct gh_entry *e = &gh_log[gh.logged++ % GH_LOG];

	e->time = gh.now - gh.began;
	e->ip = ip;
	e->value = value;
	e->pid = current->pid;
	e->kind = kind;
	e->nr = nr;
	memcpy(e->comm, current->comm, sizeof(e->comm));
	gh.hash = gh_mix(gh.hash, e->time);
	gh.hash = gh_mix(gh.hash, ip);
	gh.hash = gh_mix(gh.hash, value);
	gh.hash = gh_mix(gh.hash, ((u64)e->pid << 32) | (kind << 16) | (u16)nr);
}

/* Which interrupts get in: none, or the one that circles.c needs. */
#define GH_NONE		15UL
#define GH_ONLY_OURS	14UL

static __always_inline void gh_mask(unsigned long priority)
{
	asm volatile("mov %0, %%cr8" : : "r" (priority));
}

/* circles.c */
u64 gh_registers(const struct pt_regs *regs);
void gh_begin_to_look(void);
void gh_wind_up(void);
void gh_follow(struct pt_regs *regs);
void gh_came_round(struct pt_regs *regs);
bool gh_look_again(void);

/* clock.c */
void gh_deliver(struct pt_regs *regs);

/* order.c */
void gh_order_begin(void);

/* pauses.c */
void gh_note_stack(struct gh_stack *stack, const struct pt_regs *regs);
void gh_print_stack(const struct gh_stack *stack);
bool gh_arrives(struct gh_arrivals *last, const struct pt_regs *regs);
bool gh_find_spot(struct gh_spot *spot, unsigned long ip);
u64 gh_next_pause_end(void);
void gh_step(struct pt_regs *regs);
void gh_print_pauses(void);

/* places.c */
void gh_learn(void);
void gh_count_place(struct pt_regs *regs, int nr);
void gh_close_again(void);
void gh_print_places(void);

/* processor.c */
bool gh_processor_will_do(void);

/* memory.c */
u64 gh_hash_memory(void);
u64 gh_hash_writable(void);
void gh_print_memory(u64 first, u64 last, u64 each);
void gh_print_page(u64 pfn);

/* wire.c */
void gh_print(const char *fmt, ...) __printf(1, 2);
void gh_write(const char *text, size_t len);
char *gh_read_line(void);

/* core.c */
void gh_end(const char *why, int status, const char *text, size_t len);
void gh_stopped(struct pt_regs *regs);

#endif
