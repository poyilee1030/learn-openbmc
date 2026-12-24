/* SPDX-License-Identifier: GPL-2.0-only */
/* 在電腦上測 convert.h 時，代替 kernel 的同名檔案。只有它用到的東西 */
#ifndef TEST_LINUX_MINMAX_H
#define TEST_LINUX_MINMAX_H

#define clamp_val(val, lo, hi) \
	((val) < (lo) ? (lo) : (val) > (hi) ? (hi) : (val))

#endif
