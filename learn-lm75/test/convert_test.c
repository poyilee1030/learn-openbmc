// SPDX-License-Identifier: GPL-2.0-only
/*
 * convert.h 的測試，在電腦上跑，不用 kernel 也不用 BMC。
 * 由 tests/test_learn_lm75.py 編譯和執行。
 */
#include <limits.h>
#include <stdio.h>

#include "../convert.h"

static int failed;

static void check(const char *what, long in, long got, long want)
{
	if (got == want)
		return;
	/* 錯的時候可能有好幾萬筆，印前面幾筆就看得出規律 */
	if (failed++ < 20)
		printf("%s(%ld) 是 %ld，該是 %ld\n", what, in, got, want);
}

/* 晶片資料手冊上的表，加上每一種邊界。左邊是暫存器，右邊是千分之一度 */
static const struct {
	unsigned int reg;
	long mc;
} table[] = {
	{ 0x7d00, 125000 },	/* 手冊的上限 */
	{ 0x1900, 25000 },
	{ 0x0080, 500 },	/* 最小的一格 */
	{ 0x0000, 0 },
	{ 0xff80, -500 },	/* 負數的第一格 */
	{ 0xf580, -10500 },
	{ 0xe700, -25000 },
	{ 0xc900, -55000 },	/* 手冊的下限 */
	{ 0x7f80, 127500 },	/* 9 個 bit 放得下的最大值 */
	{ 0x8000, -128000 },	/* 和最小值 */
};

/*
 * kernel 內建的 lm75 怎麼算，從 drivers/hwmon/lm75.c 抄來的（6.18.68），
 * resolution 換成 national,lm75 的 9。
 */
static long builtin_reg_to_mc(s16 temp)
{
	return ((temp >> (16 - 9)) * 1000) >> (9 - 8);
}

static u16 builtin_mc_to_reg(long temp)
{
	temp = clamp_val(temp, -55000, 125000);
	return (u16)(DIV_ROUND_CLOSEST(temp * (1 << (9 - 8)), 1000) * (1 << (16 - 9)));
}

int main(void)
{
	unsigned int i;
	long mc;

	for (i = 0; i < sizeof(table) / sizeof(table[0]); i++)
		check("reg_to_mc", table[i].reg,
		      learn_lm75_reg_to_mc(table[i].reg), table[i].mc);

	/* 低 7 個 bit 手冊沒有定義，晶片放什麼都不能影響結果，負數也一樣 */
	check("reg_to_mc", 0x197f, learn_lm75_reg_to_mc(0x197f), 25000);
	check("reg_to_mc", 0xf5ff, learn_lm75_reg_to_mc(0xf5ff), -10500);

	/* 手冊範圍裡的每一格，寫進去再讀回來要一樣 */
	for (mc = -55000; mc <= 125000; mc += 500)
		check("來回", mc, learn_lm75_reg_to_mc(learn_lm75_mc_to_reg(mc)), mc);

	/* 不在格子上的，取最近的一格。剛好在中間時，往遠離 0 的方向 */
	check("mc_to_reg", 80249, learn_lm75_mc_to_reg(80249), 0x5000);
	check("mc_to_reg", 80250, learn_lm75_mc_to_reg(80250), 0x5080);
	check("mc_to_reg", -10249, learn_lm75_mc_to_reg(-10249), 0xf600);
	check("mc_to_reg", -10250, learn_lm75_mc_to_reg(-10250), 0xf580);

	/* 超出範圍的停在上下限，不能繞回去變成相反的溫度 */
	check("mc_to_reg", 125001, learn_lm75_mc_to_reg(125001), 0x7d00);
	check("mc_to_reg", -55001, learn_lm75_mc_to_reg(-55001), 0xc900);
	check("mc_to_reg", LONG_MAX, learn_lm75_mc_to_reg(LONG_MAX), 0x7d00);
	check("mc_to_reg", LONG_MIN, learn_lm75_mc_to_reg(LONG_MIN), 0xc900);

	/* 和內建的 lm75 比：暫存器的每一種值，和範圍內外的每一個千分之一度 */
	for (i = 0; i <= 0xffff; i++)
		check("和內建不同，reg_to_mc", i, learn_lm75_reg_to_mc(i), builtin_reg_to_mc((s16)i));
	for (mc = -130000; mc <= 130000; mc++)
		check("和內建不同，mc_to_reg", mc, learn_lm75_mc_to_reg(mc), builtin_mc_to_reg(mc));

	if (failed)
		printf("共有 %d 筆不對\n", failed);
	return failed != 0;
}
