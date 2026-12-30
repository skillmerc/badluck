/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
/* /dev/badluck, as the program inside the machine sees it. */
#ifndef _BADLUCK_UAPI_H
#define _BADLUCK_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>

struct bl_done {
	__s32	status;
	__u32	len;
	__u64	text;
};

/* Shut the outside out. The first program asks for this first. */
#define BL_BEGIN	_IO('G', 1)
/* Stand still for a point. Returns in every clone, when its run begins. */
#define BL_POINT	_IO('G', 2)
/* End the run and hand its result to the host. */
#define BL_DONE		_IOW('G', 3, struct bl_done)

#endif
