/*
 * A pool of threads, as in every textbook. main gives it three jobs at a time
 * and waits until they are done. Every wait is in a loop, and whatever is
 * changed is changed and signalled with the mutex held. So this ends, unless a
 * signal is lost.
 */
#include <gnu/libc-version.h>
#include <pthread.h>
#include <stdio.h>

#define WORKERS	4
#define ROUNDS	20

static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t more = PTHREAD_COND_INITIALIZER, less = PTHREAD_COND_INITIALIZER;
static int given, taken, done;

static void *work(void *unused)
{
	pthread_mutex_lock(&mutex);
	for (;;) {
		while (taken == given)
			pthread_cond_wait(&more, &mutex);
		taken++;
		pthread_mutex_unlock(&mutex);
		/* here it would do the job */
		pthread_mutex_lock(&mutex);
		done++;
		pthread_cond_signal(&less);
	}
	return unused;
}

static void give_a_job(void)
{
	pthread_mutex_lock(&mutex);
	given++;
	pthread_cond_signal(&more);
	pthread_mutex_unlock(&mutex);
}

static void wait_for_all(void)
{
	pthread_mutex_lock(&mutex);
	while (done < given)
		pthread_cond_wait(&less, &mutex);
	pthread_mutex_unlock(&mutex);
}

int main(void)
{
	pthread_t worker;

	setvbuf(stdout, NULL, _IONBF, 0);
	printf("glibc %s\n", gnu_get_libc_version());
	for (int i = 0; i < WORKERS; i++)
		pthread_create(&worker, NULL, work, NULL);
	for (int i = 0; i < ROUNDS; i++) {
		for (int j = 0; j < 3; j++)
			give_a_job();
		wait_for_all();
	}
	printf("%d jobs done\n", done);
	return 0;
}
