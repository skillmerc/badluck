// SPDX-License-Identifier: AGPL-3.0-only OR GPL-2.0-only
/*
 * The first program in a badluck machine, and the command "point".
 *
 * It lives in the kernel image, together with a busybox. It unpacks a root file
 * system, any distribution's, and runs the test in it, /case/run. Somewhere
 * in the middle that calls "point", and the host takes a point of the machine:
 * what came before happened once, what comes after happens in every clone of it.
 * What the test printed and how it ended goes to the host.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/sendfile.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include "uapi.h"

#define DEVICE	"/dev/badluck"
#define OURS	"/run/badluck"
#define OUTPUT	OURS "/output"
#define HOME	"/case"
#define TEST	HOME "/run"
#define TAIL	8192

/* Give the result to the host. It never returns: the machine is done. */
static void end(int device, int status, const char *text, size_t len)
{
	struct bl_done done = { .status = status, .len = len, .text = (uintptr_t)text };

	ioctl(device, BL_DONE, &done);
	fprintf(stderr, "@bl broken: %.*s\n", (int)len, text);
	for (;;)
		pause();
}

static void die(const char *what)
{
	char text[256];

	snprintf(text, sizeof(text), "%s: %s", what, strerror(errno));
	end(open(DEVICE, O_RDWR), 1, text, strlen(text));
}

static void attach(const char *type, const char *from, const char *at, const char *how)
{
	mkdir(at, 0755);
	if (mount(from, at, type, 0, how) && errno != EBUSY)
		die(at);
}

static void set(const char *setting, const char *value)
{
	int fd = open(setting, O_WRONLY | O_CLOEXEC);

	if (fd < 0 || write(fd, value, strlen(value)) < 0)
		die(setting);
	close(fd);
}

static void set_limits(void)
{
	/*
	 * A clone lives for one run, so nothing has to survive a power cut: spare
	 * the host the flushes. To programs fsync looks as it always does.
	 */
	set("/sys/block/vda/queue/write_cache", "write through");
	/*
	 * How much may wait to be written follows from how much memory is free,
	 * and that differs by a few pages from host to host. Here it does not.
	 */
	set("/proc/sys/vm/dirty_background_bytes", "16777216");
	set("/proc/sys/vm/dirty_bytes", "67108864");
}

/* Reap whatever ends, until @child does. */
static int wait_for(pid_t child)
{
	int status;
	pid_t ended;

	do {
		ended = waitpid(-1, &status, 0);
	} while (ended != child && (ended > 0 || errno == EINTR));
	return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

/* Run a tool of busybox in this directory. */
static void call(const char *directory, char *const words[])
{
	pid_t child = fork();

	if (!child) {
		if (chdir(directory) == 0)
			execv("/busybox", words);
		_exit(127);
	}
	if (child < 0 || wait_for(child))
		die(words[0]);
}

/*
 * Fill the empty file system. The host could have given us one with all files
 * in it. But a file system that was written to in the outside world is a bit
 * different each time, and nothing in here is.
 */
static void unpack(const char *archive, const char *to)
{
	call(to, (char *[]){ "cpio", "-i", "-d", "-m", "-u", "-F", (char *)archive, NULL });
	sync();
}

/* The kernel made the files in /dev before the machine was sealed, so they have the date of the outside world. */
static void date_devices(void)
{
	call("/dev", (char *[]){ "find", "/dev", "-exec", "/busybox", "touch", "{}", "+", NULL });
}

/* This program under its other name. A link would do for root, but not for others: it is the first program's file. */
static void copy_myself(const char *to)
{
	int in = open("/proc/self/exe", O_RDONLY | O_CLOEXEC);
	int out = open(to, O_WRONLY | O_CREAT | O_CLOEXEC, 0755);

	if (in < 0 || out < 0 || sendfile(out, in, NULL, 1 << 20) <= 0)
		die(to);
	close(in);
	close(out);
}

/* Make the file system at @disk the root, and mount what programs expect. */
static void enter(const char *disk)
{
	if (chdir(disk) || mount(".", "/", NULL, MS_MOVE, NULL) || chroot(".") || chdir("/"))
		die(disk);
	attach("devtmpfs", "dev", "/dev", NULL);
	attach("proc", "proc", "/proc", NULL);
	attach("sysfs", "sys", "/sys", NULL);
	attach("tmpfs", "run", "/run", NULL);
	attach("tmpfs", "shm", "/dev/shm", NULL);
	attach("devpts", "pts", "/dev/pts", NULL);
	symlink("/proc/self/fd", "/dev/fd");
	mkdir(OURS, 0755);
	copy_myself(OURS "/point");
}

/* The machine can talk to itself, as every container can. */
static void loopback(void)
{
	struct ifreq lo = { .ifr_name = "lo", .ifr_flags = IFF_UP };
	int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);

	if (fd < 0 || ioctl(fd, SIOCSIFFLAGS, &lo))
		die("lo");
	close(fd);
	fd = open("/etc/hosts", O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0644);
	if (fd >= 0) {
		dprintf(fd, "127.0.0.1 localhost\n");
		close(fd);
	}
}

/* "point": returns in every clone, when its run begins. */
static int point(void)
{
	int device = open(DEVICE, O_RDWR | O_CLOEXEC);

	sync();
	if (device < 0 || ioctl(device, BL_POINT)) {
		perror("point");
		return 1;
	}
	return 0;
}

static void begin_test(void)
{
	int fd = open(OUTPUT, O_WRONLY | O_CREAT | O_TRUNC, 0644);

	if (fd < 0)
		_exit(127);
	dup2(fd, 1);
	dup2(fd, 2);
	close(fd);
	setsid();
	setenv("PATH", OURS ":/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", 1);
	setenv("HOME", "/root", 1);
	if (chdir(HOME) == 0)
		execl(TEST, TEST, (char *)NULL);
	perror(TEST);
	_exit(127);
}

/* The last of what the test printed. */
static size_t read_output(char *text, size_t most)
{
	int fd = open(OUTPUT, O_RDONLY);
	off_t size = lseek(fd, 0, SEEK_END);
	ssize_t got;

	got = pread(fd, text, most, size > (off_t)most ? size - (off_t)most : 0);
	close(fd);
	return got > 0 ? (size_t)got : 0;
}

int main(int argc, char **argv)
{
	static char text[TAIL];
	int device, status;
	pid_t test;

	if (argc && strstr(argv[0], "point"))
		return point();
	if (getpid() != 1)
		return 64;

	attach("devtmpfs", "dev", "/dev", NULL);
	device = open(DEVICE, O_RDWR | O_CLOEXEC);
	if (device < 0 || ioctl(device, BL_BEGIN))
		die(DEVICE);
	attach("proc", "proc", "/proc", NULL);
	attach("sysfs", "sys", "/sys", NULL);
	date_devices();
	set_limits();
	attach("ext4", "/dev/vda2", "/disk", "noinit_itable");
	unpack("/dev/vdb", "/disk");
	enter("/disk");
	loopback();
	test = fork();
	if (test < 0)
		die("fork");
	if (!test)
		begin_test();
	status = wait_for(test);
	end(device, status, text, read_output(text, sizeof(text)));
}
