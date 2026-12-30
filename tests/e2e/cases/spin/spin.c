/*
 * A program that is busy in a loop, with the same in its registers each time
 * round, and then waits in loops that do nothing: for a signal, and for another
 * process, in turns.
 */
#include <signal.h>
#include <stdio.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#define TURNS 1000

static volatile sig_atomic_t rang;
static long count = 300000000;

static void ring(int signal)
{
	(void)signal;
	rang = 1;
}

int main(void)
{
	volatile int *turn = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	int me;

	asm volatile("1: decq %0; jnz 1b" : "+m"(count));
	printf("counted down to %ld\n", count);

	signal(SIGALRM, ring);
	alarm(1);
	while (!rang)
		;
	printf("the alarm rang\n");
	fflush(stdout);

	me = fork() == 0;
	for (int i = 0; i < TURNS; i++) {
		while (*turn != me)
			;
		*turn = !me;
	}
	if (me)
		return 0;
	wait(NULL);
	printf("%d turns each\n", TURNS);
	return 0;
}
