// SPDX-License-Identifier: GPL-2.0
/*
 * The life of a badluck machine.
 *
 * BL_BEGIN: the first program asks for it before it does anything else. From
 * then on no interrupt from outside is delivered, and all that a program can
 * see is the same in every boot: time, date, process numbers, random numbers.
 *
 * BL_POINT: the machine stands still in bl_read_line(), interrupts off, and
 * the host takes a point of it. Every clone continues there with the line it
 * is given. From that line on nothing but the line decides what happens. A
 * line can ask the machine to stand still once more on its way. Then the host
 * can take a point there too, and its clones are given other lines.
 *
 * BL_DONE: the run is over, and its result goes to the host.
 */
#include <linux/delay.h>
#include <linux/fs.h>
#include <linux/hrtimer.h>
#include <linux/idr.h>
#include <linux/jiffies.h>
#include <linux/kernel.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/pid_namespace.h>
#include <linux/sched/signal.h>
#include <linux/slab.h>
#include <linux/timekeeping.h>
#include <linux/uaccess.h>
#include <asm/msr.h>
#include <asm/special_insns.h>
#include <asm/tlbflush.h>
#include <asm/tsc.h>
#include <vdso/datapage.h>
#include "internal.h"
#include "uapi.h"

int bl_sealed __read_mostly;
struct bl_state bl;
struct bl_entry bl_log[BL_LOG] __aligned(PAGE_SIZE);

/* where every boot begins, later than any boot takes to get there */
#define FIRST_MOMENT	(1000ULL * NSEC_PER_SEC)
#define FIRST_JIFFY	(INITIAL_JIFFIES + FIRST_MOMENT / TICK_NSEC + 3 * HZ)
#define FIRST_DATE	1798761600	/* 1 January 2027, 0:00 UTC */
#define FIRST_PID	100

/* What the processor itself has to know. A clone may have lost it. */
static void hold_processor(void)
{
	bl_hush_wire();
	bl_begin_to_look();
	cr4_set_bits_irqsoff(X86_CR4_TSD);
	wrmsrq_safe(MSR_MISC_FEATURES_ENABLES, MSR_MISC_FEATURES_ENABLES_CPUID_FAULT);
}

/*
 * Move the clock forward to @moment, in ns since boot. How far the counter is
 * by then differs from boot to boot, so bl.base remembers where it began.
 */
static void jump_to(u64 moment)
{
	bl.now += moment - ktime_get_ns();
	bl.base = bl.now - moment;
}

/* A new run, that nothing has happened in. */
static void set_defaults(void)
{
	bl.began = bl.now;
	bl.until = bl.now + 600ULL * NSEC_PER_SEC;
	bl.most_exits = 50 * 1000 * 1000;
	bl.dice = 0;
	bl.exits = 0;
	bl.hash = 0;
	bl.logged = 0;
	bl.looked = 0;
	bl.hash_memory = false;
	bl.learn = 0;
}

/* From now on another future. */
static void begin_future(u64 rand)
{
	bl.followed = NULL;
	bl.anybody_waits = false;
	bl.moved = false;
	hold_processor();
	bl_order_begin();
	bl_seed_random(rand);
}

/*
 * One of them: <who>:<address>~<sum of the code>*<arrival>[-<last>]+<microseconds>
 * where <who> is <pid>.<execs> or "any".
 */
static bool read_pause(char *text, struct bl_pause *pause)
{
	char *where = strchr(text, ':'), *how_long = strchr(text, '+');
	u64 length;

	if (!where || !how_long)
		return false;
	*where++ = 0;
	*how_long++ = 0;
	if (strcmp(text, "any") &&
	    (sscanf(text, "%u.%u", &pause->pid, &pause->execs) != 2 || !pause->pid))
		return false;
	switch (sscanf(where, "%llx~%hx*%u-%u", &pause->ip, &pause->code, &pause->first, &pause->last)) {
	case 3:
		pause->last = pause->first;
		break;
	case 4:
		break;
	default:
		return false;
	}
	if (kstrtou64(how_long, 10, &length))
		return false;
	pause->length = length * NSEC_PER_USEC;
	return pause->first && pause->first <= pause->last && pause->ip < TASK_SIZE_MAX;
}

static int read_pauses(char *text)
{
	char *one;

	while ((one = strsep(&text, ",")) != NULL) {
		if (!*one)
			continue;
		if (bl.npauses == BL_PAUSES)
			return -EINVAL;
		bl.pauses[bl.npauses] = (struct bl_pause){ };
		if (!read_pause(one, &bl.pauses[bl.npauses]))
			return -EINVAL;
		bl.npauses++;
	}
	return 0;
}

/* seed=1 rand=2 turns=3 pauses=... stop=<exits> limit=<virtual ms> mem=1 learn=<virtual ns> */
static int read_future(char *text, u64 *rand)
{
	char *word;

	bl.seed = 0;
	bl.turns = 0;
	bl.npauses = 0;
	bl.pause_end = 0;
	bl.stop = 0;
	*rand = 0;
	while ((word = strsep(&text, " ")) != NULL) {
		char *value = strchr(word, '=');
		u64 number = 0;

		if (!*word)
			continue;
		if (!value)
			return -EINVAL;
		*value++ = 0;
		if (!strcmp(word, "pauses")) {
			if (read_pauses(value))
				return -EINVAL;
			continue;
		}
		if (kstrtou64(value, 0, &number))
			return -EINVAL;
		if (!strcmp(word, "seed"))
			bl.seed = number;
		else if (!strcmp(word, "rand"))
			*rand = number;
		else if (!strcmp(word, "turns"))
			bl.turns = number;
		else if (!strcmp(word, "stop"))
			bl.stop = number;
		else if (!strcmp(word, "limit"))
			bl.until = bl.now + number * NSEC_PER_MSEC;
		else if (!strcmp(word, "mem"))
			bl.hash_memory = number;
		else if (!strcmp(word, "learn"))
			bl.learn = number;
		else
			return -EINVAL;
	}
	return 0;
}

static void print_log(char *text)
{
	static const char * const kinds[] = { "enter", "exit", "idle", "pause", "wait" };
	u64 first = 0, count = 0, i;

	if (sscanf(text, "%llu %llu", &first, &count) != 2)
		return bl_print("@bl what?\n");
	for (i = first; i < first + count && i < bl.logged; i++) {
		struct bl_entry *e = &bl_log[i % BL_LOG];

		if (i + BL_LOG < bl.logged)
			continue;
		bl_print("@bl log %llu %llu %s %u %d %llx %llx %.16s\n", i, e->time,
			 kinds[e->kind], e->pid, e->nr, e->ip, e->value, e->comm);
	}
	bl_print("@bl log end\n");
}

/*
 * Answer the host's lines, until one says "run" and which future it shall be.
 * After the run (@rand is NULL) there is no more of that.
 */
static void obey(u64 *rand)
{
	for (;;) {
		char *line = bl_read_line();
		char *rest = strchr(line, ' ');
		u64 a, b, c;

		if (rest)
			*rest++ = 0;
		else
			rest = line + strlen(line);
		if (!strcmp(line, "log")) {
			print_log(rest);
		} else if (!strcmp(line, "pauses")) {
			bl_print_pauses();
		} else if (!strcmp(line, "places")) {
			bl_print_places(!strcmp(rest, "all"));
		} else if (!strcmp(line, "mem")) {
			if (sscanf(rest, "%llx %llx %llx", &a, &b, &c) == 3 && c)
				bl_print_memory(a, b, c);
		} else if (!strcmp(line, "page")) {
			if (sscanf(rest, "%llx", &a) == 1 && pfn_valid(a))
				bl_print_page(a);
		} else if (!strcmp(line, "hello")) {
			bl_print("@bl hello\n");
		} else if (rand && !strcmp(line, "run") && !read_future(rest, rand)) {
			return;
		} else {
			bl_print("@bl what?\n");
		}
	}
}

/* The run has come to the exit that it was asked to stop at. */
void bl_stopped(struct pt_regs *regs)
{
	u64 rand;

	bl_note_stack(&bl.stack, regs);
	bl_print("@bl stopped event=%llu time=%llu pid=%u nr=%ld comm=%s\n", bl.logged - 1,
		 bl.now - bl.began, current->pid, (long)regs->orig_ax, current->comm);
	bl_print_stack(&bl.stack);
	bl_print("@bl stopped end\n");
	obey(&rand);
	begin_future(rand);
	set_tsk_need_resched(current);
}

/* The run is over. The machine stays, to be asked about it. */
void bl_end(const char *why, int status, const char *text, size_t len)
{
	u64 memory;

	local_irq_disable();
	memory = bl.hash_memory ? bl_hash_memory() : 0;
	bl_print("@bl text %zu\n", len);
	bl_write(text, len);
	bl_print("\n@bl end why=\"%s\" status=%d exits=%llu events=%llu time=%llu trace=%016llx memory=%016llx\n",
		 why, status, bl.exits, bl.logged, bl.now - bl.began, bl.hash, memory);
	obey(NULL);
}

/*
 * Rest until a full second, and a bit more for what is due just then. In a
 * new boot Linux does a few small things at other moments; none of that is
 * left in the clock afterwards.
 */
static void settle(void)
{
	ktime_t second = ns_to_ktime(roundup(ktime_get_ns(), NSEC_PER_SEC));

	set_current_state(TASK_UNINTERRUPTIBLE);
	schedule_hrtimeout(&second, HRTIMER_MODE_ABS);
	local_irq_disable();
	jump_to(ktime_to_ns(second) + NSEC_PER_MSEC);
	local_irq_enable();
}

/* Programs read how often the clock was set, and that differs from boot to boot. */
static void set_clock(void)
{
	static const struct timespec64 date = { .tv_sec = FIRST_DATE };

	WRITE_ONCE(jiffies_64, FIRST_JIFFY);
	bl_forget_idle_time();
	do_settimeofday64(&date);
	vdso_k_time_data->clock_data[CS_HRES_COARSE].seq = 0;
	vdso_k_time_data->clock_data[CS_RAW].seq = 0;
}

/* This program started Linux. How long that took, and with how many stops, is not the same in every boot. */
static void forget_past(struct task_struct *me)
{
	local_irq_disable();
	me->start_time = me->start_boottime = 0;
	me->utime = me->stime = 0;
	me->se.sum_exec_runtime = me->se.prev_sum_exec_runtime = 0;
	me->nvcsw = me->nivcsw = 0;
	local_irq_enable();
}

static long begin(void)
{
	if (bl_sealed)
		return -EBUSY;
	if (!bl_processor_will_do())
		return -ENODEV;
	if (!bl_open_vdso())
		return -ENOMEM;
	msleep(100);			/* let the disk finish what it has */
	if (ktime_get_ns() > FIRST_MOMENT)
		return -ETIME;
	local_irq_disable();
	bl.now = rdtsc();
	bl_sealed = 1;
	hold_processor();
	jump_to(FIRST_MOMENT);
	bl.timer = bl.now;		/* the timer handler sets the real one */
	set_defaults();
	bl_order_begin();
	bl_seed_random(0);
	local_irq_enable();
	settle();			/* Linux catches up with the clock, */
	bl_even_out_workers();
	settle();			/* and does what it wanted to do in the meantime */
	set_clock();
	forget_past(current);
	idr_set_cursor(&init_pid_ns.idr, FIRST_PID);
	bl_seed_random(0);
	return 0;
}

static long point(void)
{
	u64 rand;

	if (!bl_sealed)
		return -EINVAL;
	settle();
	local_irq_disable();
	set_defaults();
	bl_print("@bl point\n");
	obey(&rand);
	begin_future(rand);
	if (bl.learn)
		bl_watch();
	bl.running = true;
	local_irq_enable();
	return 0;
}

static long done(struct bl_done __user *arg)
{
	struct bl_done d;
	char *text;

	if (copy_from_user(&d, arg, sizeof(d)))
		return -EFAULT;
	if (!bl_sealed)
		return -EINVAL;
	d.len = min_t(u32, d.len, 16384);
	text = memdup_user(u64_to_user_ptr(d.text), d.len);
	if (IS_ERR(text))
		return PTR_ERR(text);
	bl_end(bl.running ? "done" : "over before its point", d.status, text, d.len);
	return 0;
}

static long bl_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	switch (cmd) {
	case BL_BEGIN:
		return begin();
	case BL_POINT:
		return point();
	case BL_DONE:
		return done((void __user *)arg);
	}
	return -ENOTTY;
}

static const struct file_operations bl_fops = {
	.owner		= THIS_MODULE,
	.unlocked_ioctl	= bl_ioctl,
};

static struct miscdevice bl_device = {
	.minor	= MISC_DYNAMIC_MINOR,
	.name	= "badluck",
	.fops	= &bl_fops,
	.mode	= 0666,
};

static int __init bl_init(void)
{
	return misc_register(&bl_device);
}
device_initcall(bl_init);
