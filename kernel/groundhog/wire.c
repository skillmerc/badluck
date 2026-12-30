// SPDX-License-Identifier: GPL-2.0
/*
 * The wire to the host: the first serial port, read and written by asking it
 * over and over. How often we had to ask leaves no trace in memory.
 */
#include <linux/kernel.h>
#include <linux/processor.h>
#include <linux/serial_reg.h>
#include <linux/string.h>
#include <asm/io.h>
#include "internal.h"

#define PORT	0x3f8
#define FIFO	16

void gh_write(const char *text, size_t len)
{
	size_t i;

	for (i = 0; i < len; i++) {
		/* a port that is empty takes a whole FIFO at once */
		while (i % FIFO == 0 && !(inb(PORT + UART_LSR) & UART_LSR_THRE))
			cpu_relax();
		outb(text[i], PORT + UART_TX);
	}
}

void gh_print(const char *fmt, ...)
{
	va_list args;

	va_start(args, fmt);
	vscnprintf(gh.out, sizeof(gh.out), fmt, args);
	va_end(args);
	gh_write(gh.out, strlen(gh.out));
}

/* Wait for a line. Each clone of the machine wakes up in this loop. */
char *gh_read_line(void)
{
	size_t n = 0;

	for (;;) {
		char c;

		while (!(inb(PORT + UART_LSR) & UART_LSR_DR))
			cpu_relax();
		c = inb(PORT + UART_RX);
		if (c == '\r')
			continue;
		if (c == '\n')
			break;
		if (n < sizeof(gh.line) - 1)
			gh.line[n++] = c;
	}
	gh.line[n] = 0;
	return gh.line;
}
