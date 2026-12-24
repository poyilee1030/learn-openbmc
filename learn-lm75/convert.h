/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * 晶片暫存器和溫度之間的換算。不碰硬體，所以能單獨編來測，見 test/convert_test.c。
 *
 * 暫存器是 16 bit，由高到低：
 *
 *	S TTTTTTT H xxxxxxx
 *
 *	S        正負號（二的補數）
 *	TTTTTTT  整數的度數
 *	H        半度
 *	xxxxxxx  低 7 個 bit，LM75 的手冊說沒有定義，不能相信
 *
 * hwmon 規定溫度的單位是千分之一度（mc，millidegree Celsius），所以一格是 500。
 */
#ifndef LEARN_LM75_CONVERT_H
#define LEARN_LM75_CONVERT_H

#include <linux/math.h>
#include <linux/minmax.h>
#include <linux/types.h>

#define LEARN_LM75_STEP	500	/* 一格是千分之幾度 */
#define LEARN_LM75_UNIT	128	/* 一格在暫存器裡是多少，也就是 1 << 7 */

/* 手冊說這顆晶片能用的範圍 */
#define LEARN_LM75_MIN	(-55000)
#define LEARN_LM75_MAX	125000

static inline long learn_lm75_reg_to_mc(u16 reg)
{
	/*
	 * 先當成有號數，再右移，負的才會一直是負的。右移同時丟掉低 7 個 bit，
	 * 而且一律往下：-10.3 度是 -10.5，不是 -10
	 */
	return ((s16)reg >> 7) * LEARN_LM75_STEP;
}

static inline u16 learn_lm75_mc_to_reg(long mc)
{
	/* 別人可以寫任何數字進來。先夾在範圍裡，不然超過的會繞回去，變成相反的溫度 */
	mc = clamp_val(mc, LEARN_LM75_MIN, LEARN_LM75_MAX);

	/* 用乘的，不用左移：負數左移在 C 裡沒有定義 */
	return DIV_ROUND_CLOSEST(mc, LEARN_LM75_STEP) * LEARN_LM75_UNIT;
}

#endif
