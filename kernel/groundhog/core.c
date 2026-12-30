// SPDX-License-Identifier: GPL-2.0
/*
 * The life of a groundhog machine.
 *
 * GH_BEGIN: the first program asks for it before it does anything else. From
 * then on no interrupt from outside is delivered, and all that a program can
 * see is the same in every boot: time, date, process numbers, random numbers.
 *
 * GH_POINT: the machine stands still in gh_read_line(), interrupts off, and
 * the host takes a point of it. Every clone continues there with the line it
 * is given. From that line on nothing but the line decides what happens. A
 * line can ask the machine to stand still once more on its way. Then the host
 * can take a point there too, and its clones are given other lines.
 *
 * GH_DONE: the run is over, and its result goes to the host.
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
#include "internal.h"
#include "uapi.h"

int gh_sealed __read_mostly;
struct gh_state gh;
struct gh_entry gh_log[GH_LOG] __aligned(PAGE_SIZE);


/* where every boot begins, later than any boot takes to get there */
#define FIRST_MOMENT	(1000ULL * NSEC_PER_SEC)
#define FIRST_JIFFY	(INITIAL_JIFFIES + FIRST_MOMENT / TICK_NSEC + 3 * HZ)
#define FIRST_DATE	1798761600	/* 1 January 2027, 0:00 UTC */
#define FIRST_PID	100

/* What the processor itself has to know. A clone may have lost it. */
static void hold_processor(void)
{
	gh_mask(GH_NONE);
	gh_begin_to_look();
	cr4_set_bits_irqsoff(X86_CR4_TSD);
	wrmsrq_safe(MSR_MISC_FEATURES_ENABLES, MSR_MISC_FEATURES_ENABLES_CPUID_FAULT);
}

/*
 * Move the clock forward to @moment, in ns since boot. How far the counter is
 * by then differs from boot to boot, so gh.base remembers where it began.
 */
static void jump_to(u64 moment)
{
	gh.now += moment - ktime_get_ns();
	gh.base = gh.now - moment;
}

/* A new run, that nothing has happened in. */
static void set_defaults(void)
{
	gh.began = gh.now;
	gh.until = gh.now + 600ULL * NSEC_PER_SEC;
	gh.most_exits = 50 * 1000 * 1000;
	gh.dice = 0;
	gh.exits = 0;
	gh.hash = 0;
	gh.logged = 0;
	gh.looked = 0;
	gh.hash_memory = false;
	gh.learn = false;
}

/* From now on another future. */
static void begin_future(u64 rand)
{
	gh.last_pid = 0;
	gh.streak = 0;
	gh.followed = NULL;
	gh.anybody_waits = false;
	gh.moved = false;
	hold_processor();
	gh_order_begin();
	gh_seed_random(rand);
}

/* pauses=<pid>.<execs>:<address>*<arrivals>+<microseconds>,... */
static int read_pauses(char *text)
{
	char *one;

	while ((one = strsep(&text, ",")) != NULL) {
		struct gh_pause *pause = &gh.pauses[gh.npauses];
		u64 length;

		if (!*one)
			continue;
		if (gh.npauses == GH_PAUSES)
			return -EINVAL;
		memset(pause, 0, sizeof(*pause));
		if (sscanf(one, "%u.%u:%llx*%u+%llu", &pause->pid, &pause->execs, &pause->ip,
			   &pause->togo, &length) != 5 ||
		    !pause->togo || pause->ip >= TASK_SIZE_MAX)
			return -EINVAL;
		pause->length = length * NSEC_PER_USEC;
		gh.npauses++;
	}
	return 0;
}

/* seed=1 rand=2 pauses=... stop=<exits> limit=<virtual ms> mem=1 learn=1 */
static int read_future(char *text, u64 *rand)
{
	char *word;

	gh.seed = 0;
	gh.npauses = 0;
	gh.pause_end = 0;
	gh.stop = 0;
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
			gh.seed = number;
		else if (!strcmp(word, "rand"))
			*rand = number;
		else if (!strcmp(word, "stop"))
			gh.stop = number;
		else if (!strcmp(word, "limit"))
			gh.until = gh.now + number * NSEC_PER_MSEC;
		else if (!strcmp(word, "mem"))
			gh.hash_memory = number;
		else if (!strcmp(word, "learn"))
			gh.learn = number;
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
		return gh_print("@gh what?\n");
	for (i = first; i < first + count && i < gh.logged; i++) {
		struct gh_entry *e = &gh_log[i % GH_LOG];

		if (i + GH_LOG < gh.logged)
			continue;
		gh_print("@gh log %llu %llu %s %u %d %llx %llx %.16s\n", i, e->time,
			 kinds[e->kind], e->pid, e->nr, e->ip, e->value, e->comm);
	}
	gh_print("@gh log end\n");
}

/*
 * Answer the host's lines, until one says "run" and which future it shall be.
 * After the run (@rand is NULL) there is no more of that.
 */
static void obey(u64 *rand)
{
	for (;;) {
		char *line = gh_read_line();
		char *rest = strchr(line, ' ');
		u64 a, b, c;

		if (rest)
			*rest++ = 0;
		else
			rest = line + strlen(line);
		if (!strcmp(line, "log")) {
			print_log(rest);
		} else if (!strcmp(line, "pauses")) {
			gh_print_pauses();
		} else if (!strcmp(line, "places")) {
			gh_print_places();
		} else if (!strcmp(line, "mem")) {
			if (sscanf(rest, "%llx %llx %llx", &a, &b, &c) == 3 && c)
				gh_print_memory(a, b, c);
		} else if (!strcmp(line, "page")) {
			if (sscanf(rest, "%llx", &a) == 1 && pfn_valid(a))
				gh_print_page(a);
		} else if (!strcmp(line, "hello")) {
			gh_print("@gh hello\n");
		} else if (rand && !strcmp(line, "run") && !read_future(rest, rand)) {
			return;
		} else {
			gh_print("@gh what?\n");
		}
	}
}

/* The run has come to the exit that it was asked to stop at. */
void gh_stopped(struct pt_regs *regs)
{
	u64 rand;

	gh_note_stack(&gh.stack, regs);
	gh_print("@gh stopped event=%llu time=%llu pid=%u nr=%ld comm=%s\n", gh.logged - 1,
		 gh.now - gh.began, current->pid, (long)regs->orig_ax, current->comm);
	gh_print_stack(&gh.stack);
	gh_print("@gh stopped end\n");
	obey(&rand);
	begin_future(rand);
	set_tsk_need_resched(current);
}

/* The run is over. The machine stays, to be asked about it. */
void gh_end(const char *why, int status, const char *text, size_t len)
{
	u64 memory;

	local_irq_disable();
	memory = gh.hash_memory ? gh_hash_memory() : 0;
	gh_print("@gh text %zu\n", len);
	gh_write(text, len);
	gh_print("\n@gh end why=\"%s\" status=%d exits=%llu events=%llu time=%llu trace=%016llx memory=%016llx\n",
		 why, status, gh.exits, gh.logged, gh.now - gh.began, gh.hash, memory);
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

static long begin(void)
{
	static const struct timespec64 date = { .tv_sec = FIRST_DATE };

	if (gh_sealed)
		return -EBUSY;
	if (!gh_processor_will_do())
		return -ENODEV;
	msleep(100);			/* let the disk finish what it has */
	if (ktime_get_ns() > FIRST_MOMENT)
		return -ETIME;
	local_irq_disable();
	gh.now = rdtsc();
	gh_sealed = 1;
	hold_processor();
	jump_to(FIRST_MOMENT);
	gh.timer = gh.now;		/* the timer handler sets the real one */
	set_defaults();
	gh_order_begin();
	local_irq_enable();
	settle();			/* Linux catches up with the clock */
	WRITE_ONCE(jiffies_64, FIRST_JIFFY);
	gh_forget_idle_time();
	do_settimeofday64(&date);
	idr_set_cursor(&init_pid_ns.idr, FIRST_PID);
	gh_seed_random(0);
	return 0;
}

static long point(void)
{
	u64 rand;

	if (!gh_sealed)
		return -EINVAL;
	settle();
	local_irq_disable();
	set_defaults();
	gh_print("@gh point\n");
	obey(&rand);
	begin_future(rand);
	if (gh.learn)
		gh_learn();
	gh.running = true;
	local_irq_enable();
	return 0;
}

static long done(struct gh_done __user *arg)
{
	struct gh_done d;
	char *text;

	if (copy_from_user(&d, arg, sizeof(d)))
		return -EFAULT;
	if (!gh_sealed)
		return -EINVAL;
	d.len = min_t(u32, d.len, 16384);
	text = memdup_user(u64_to_user_ptr(d.text), d.len);
	if (IS_ERR(text))
		return PTR_ERR(text);
	gh_end(gh.running ? "done" : "over before its point", d.status, text, d.len);
	return 0;
}

static long gh_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	switch (cmd) {
	case GH_BEGIN:
		return begin();
	case GH_POINT:
		return point();
	case GH_DONE:
		return done((void __user *)arg);
	}
	return -ENOTTY;
}

static const struct file_operations gh_fops = {
	.owner		= THIS_MODULE,
	.unlocked_ioctl	= gh_ioctl,
};

static struct miscdevice gh_device = {
	.minor	= MISC_DYNAMIC_MINOR,
	.name	= "groundhog",
	.fops	= &gh_fops,
};

static int __init gh_init(void)
{
	return misc_register(&gh_device);
}
device_initcall(gh_init);
