/* Two threads count together: with a plain instruction, with a locked one, and with a mutex. */
#include <pthread.h>
#include <stdio.h>

#define EACH 1000

static int plain, locked, guarded;
static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;

static void *count(void *unused)
{
	for (int i = 0; i < EACH; i++) {
		asm volatile("incl %0" : "+m"(plain));
		asm volatile("lock incl %0" : "+m"(locked));
		pthread_mutex_lock(&mutex);
		guarded++;
		pthread_mutex_unlock(&mutex);
	}
	return unused;
}

int main(void)
{
	pthread_t other;

	pthread_create(&other, NULL, count, NULL);
	count(NULL);
	pthread_join(other, NULL);
	printf("plain %d, locked %d, guarded %d\n", plain, locked, guarded);
	return plain != 2 * EACH;
}
