/* SPDX-License-Identifier: GPL-2.0-only */
/* 在電腦上測 convert.h 時，代替 kernel 的同名檔案。只有它用到的東西 */
#ifndef TEST_LINUX_MATH_H
#define TEST_LINUX_MATH_H

/* 除完取最近的整數，剛好一半時遠離 0。和 kernel 的一樣，除數要是正的 */
#define DIV_ROUND_CLOSEST(x, divisor) \
	(((x) < 0 ? (x) - (divisor) / 2 : (x) + (divisor) / 2) / (divisor))

#endif
