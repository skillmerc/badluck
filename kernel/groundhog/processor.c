// SPDX-License-Identifier: GPL-2.0
/*
 * What a program may ask the processor itself: the time (RDTSC) and what it
 * can do (CPUID). Both are made to fault in user space and are answered here.
 *
 * Every host answers CPUID the same way: with a Haswell that has everything of
 * x86-64-v3. So a program takes the same path on every host. The name is
 * Intel's, because the C library believes nothing that a stranger tells it.
 * Some things are left out though all of these processors have them. RDRAND
 * and RDSEED cannot be made to repeat themselves. XSAVEOPT, XSAVEC and XSAVES
 * leave out what they find unused, and what they find depends on when the host
 * last looked. ERMS makes the C library copy with string instructions, which
 * are slow to follow.
 */
#include <linux/bits.h>
#include <linux/printk.h>
#include <linux/ptrace.h>
#include <linux/seq_file.h>
#include <asm/cpuid/api.h>
#include <asm/insn-eval.h>
#include "internal.h"

struct answer {
	u32 leaf, sub;
	u32 a, b, c, d;
	bool needed;	/* the bits must be there for real */
};

#define TEXT(a, b, c, d) ((a) | (b) << 8 | (c) << 16 | (u32)(d) << 24)
#define CACHE(level, type, ways, kib) .a = (type) | (level) << 5 | BIT(8), \
	.b = ((ways) - 1) << 22 | 63, .c = (kib) * 1024 / 64 / (ways) - 1

static const struct answer answers[] = {
	{ .leaf = 0, .a = 0xd, .b = TEXT('G', 'e', 'n', 'u'),
	  .d = TEXT('i', 'n', 'e', 'I'), .c = TEXT('n', 't', 'e', 'l') },
	{ .leaf = 1, .a = 0x306c3, .b = 8 << 8 },
	/* SSE3 PCLMUL SSSE3 FMA CX16 SSE4.1 SSE4.2 MOVBE POPCNT AES XSAVE OSXSAVE AVX F16C;
	   FPU TSC CX8 CMOV CLFLUSH MMX FXSR SSE SSE2 */
	{ .leaf = 1, .needed = true,
	  .c = BIT(0) | BIT(1) | BIT(9) | BIT(12) | BIT(13) | BIT(19) | BIT(20) | BIT(22) |
	       BIT(23) | BIT(25) | BIT(26) | BIT(27) | BIT(28) | BIT(29),
	  .d = BIT(0) | BIT(4) | BIT(8) | BIT(15) | BIT(19) | BIT(23) | BIT(24) | BIT(25) | BIT(26) },
	/* "for the caches see leaf 4", and there they are */
	{ .leaf = 2, .a = 0xff01 },
	{ .leaf = 4, .sub = 0, CACHE(1, 1, 8, 32) },
	{ .leaf = 4, .sub = 1, CACHE(1, 2, 8, 32) },
	{ .leaf = 4, .sub = 2, CACHE(2, 3, 8, 256) },
	{ .leaf = 4, .sub = 3, CACHE(3, 3, 16, 8192) },
	/* FSGSBASE BMI1 AVX2 BMI2 */
	{ .leaf = 7, .needed = true, .b = BIT(0) | BIT(3) | BIT(5) | BIT(8) },
	/* the size of the registers that XSAVE stores: x87, SSE and AVX */
	{ .leaf = 0xd, .a = 7, .b = 832, .c = 832 },
	{ .leaf = 0xd, .sub = 2, .a = 256, .b = 576 },
	{ .leaf = 0x80000000, .a = 0x80000008 },
	/* LAHF LZCNT; SYSCALL NX RDTSCP LM */
	{ .leaf = 0x80000001, .needed = true, .c = BIT(0) | BIT(5),
	  .d = BIT(11) | BIT(20) | BIT(27) | BIT(29) },
	{ .leaf = 0x80000002, .a = TEXT('g', 'r', 'o', 'u'), .b = TEXT('n', 'd', 'h', 'o'),
	  .c = TEXT('g', ' ', 'x', '8'), .d = TEXT('6', '-', '6', '4') },
	{ .leaf = 0x80000003, .a = TEXT('-', 'v', '3', 0) },
	{ .leaf = 0x80000008, .a = 48 << 8 | 48 },
};

/* The same as /proc/cpuinfo tells it. */
void gh_show_cpuinfo(struct seq_file *m)
{
	seq_puts(m, "processor\t: 0\n"
		 "vendor_id\t: GenuineIntel\n"
		 "cpu family\t: 6\n"
		 "model\t\t: 60\n"
		 "model name\t: groundhog x86-64-v3\n"
		 "stepping\t: 3\n"
		 "cpu MHz\t\t: 1000.000\n"
		 "cache size\t: 8192 KB\n"
		 "physical id\t: 0\n"
		 "siblings\t: 1\n"
		 "core id\t\t: 0\n"
		 "cpu cores\t: 1\n"
		 "apicid\t\t: 0\n"
		 "fpu\t\t: yes\n"
		 "cpuid level\t: 13\n"
		 "flags\t\t: fpu tsc cx8 cmov clflush mmx fxsr sse sse2 syscall nx rdtscp lm pni "
		 "pclmulqdq ssse3 fma cx16 sse4_1 sse4_2 movbe popcnt aes xsave avx f16c lahf_lm abm "
		 "fsgsbase bmi1 avx2 bmi2\n"
		 "clflush size\t: 64\n"
		 "address sizes\t: 48 bits physical, 48 bits virtual\n\n");
}

/* The same as the kernel tells every program it starts, in AT_HWCAP. */
u32 gh_hwcap(void)
{
	int i;

	for (i = 0; !(answers[i].leaf == 1 && answers[i].needed); i++)
		;
	return answers[i].d;
}

static bool has_subleaves(u32 leaf)
{
	return leaf == 4 || leaf == 7 || leaf == 0xb || leaf == 0xd;
}

static void answer_cpuid(struct pt_regs *regs)
{
	u32 leaf = regs->ax, sub = has_subleaves(leaf) ? regs->cx : 0;
	int i;

	regs->ax = regs->bx = regs->cx = regs->dx = 0;
	for (i = 0; i < ARRAY_SIZE(answers); i++) {
		if (answers[i].leaf != leaf || answers[i].sub != sub)
			continue;
		regs->ax |= answers[i].a;
		regs->bx |= answers[i].b;
		regs->cx |= answers[i].c;
		regs->dx |= answers[i].d;
	}
}

/* Does the host have all that programs will be told it has? */
bool gh_processor_will_do(void)
{
	u32 a, b, c, d;
	int i;

	for (i = 0; i < ARRAY_SIZE(answers); i++) {
		const struct answer *want = &answers[i];

		if (!want->needed)
			continue;
		cpuid_count(want->leaf, want->sub, &a, &b, &c, &d);
		if ((b & want->b) == want->b && (c & want->c) == want->c && (d & want->d) == want->d)
			continue;
		pr_err("groundhog: this host is no x86-64-v3, leaf %x lacks %x %x %x\n",
		       want->leaf, want->b & ~b, want->c & ~c, want->d & ~d);
		return false;
	}
	return true;
}

static void answer_rdtsc(struct pt_regs *regs)
{
	u64 now = gh_ticks();

	regs->ax = (u32)now;
	regs->dx = now >> 32;
}

/* A general protection fault in user space. True: it was one of the above. */
bool gh_fixup_gp(struct pt_regs *regs)
{
	unsigned char code[MAX_INSN_SIZE];
	int got = insn_fetch_from_user(regs, code);

	if (got < 2 || code[0] != 0x0f)
		return false;
	if (code[1] == 0xa2) {
		answer_cpuid(regs);
		regs->ip += 2;
		return true;
	}
	if (code[1] == 0x31) {
		answer_rdtsc(regs);
		regs->ip += 2;
		return true;
	}
	if (got >= 3 && code[1] == 0x01 && code[2] == 0xf9) {	/* RDTSCP */
		answer_rdtsc(regs);
		regs->cx = 0;
		regs->ip += 3;
		return true;
	}
	return false;
}
