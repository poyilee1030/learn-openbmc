// SPDX-License-Identifier: GPL-2.0-only
/*
 * LM75 溫度感測器的 hwmon 驅動，自己寫一次，代替 kernel 內建的 drivers/hwmon/lm75.c。
 *
 * 只做一種型號：9 bit，一格 0.5 度。提供三個 sysfs 檔案：
 *	temp1_input	現在的溫度，唯讀
 *	temp1_max	超過這個溫度，晶片的警告腳位會動作
 *	temp1_max_hyst	降到這個溫度以下才解除
 */
#include <linux/bits.h>
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/hwmon.h>
#include <linux/i2c.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>

#include "convert.h"

/* 晶片的四個暫存器。除了 CONF 是 1 個 byte，其他都是 2 個 */
#define REG_TEMP	0x00
#define REG_CONF	0x01
#define REG_HYST	0x02
#define REG_MAX		0x03

#define CONF_SHUTDOWN	BIT(0)	/* 1 是休眠，不量溫度 */

#define CONVERSION_MS	300	/* 等它量完一次。手冊說通常是 100 毫秒，多留一些 */

/* hwmon 的屬性是哪一個暫存器。負的是錯誤碼 */
static int learn_lm75_reg(u32 attr)
{
	switch (attr) {
	case hwmon_temp_input:
		return REG_TEMP;
	case hwmon_temp_max:
		return REG_MAX;
	case hwmon_temp_max_hyst:
		return REG_HYST;
	default:
		return -EOPNOTSUPP;
	}
}

/*
 * 有人讀 sysfs 的檔案時，hwmon 核心會呼叫它。成功回 0，溫度放進 *val；失敗回負的錯誤碼，
 * 讀檔案的人就會看到那個錯誤。不能自己編一個溫度出來
 */
static int learn_lm75_read(struct device *dev, enum hwmon_sensor_types type,
			   u32 attr, int channel, long *val)
{
	struct i2c_client *client = dev_get_drvdata(dev);
	int reg = learn_lm75_reg(attr);
	int raw;

	if (reg < 0)
		return reg;

	/* 晶片先送高的 byte，SMBus 規定先送低的，所以要用會對調的這一個 */
	raw = i2c_smbus_read_word_swapped(client, reg);
	if (raw < 0)
		return raw;

	*val = learn_lm75_reg_to_mc(raw);
	return 0;
}

/* 寫 sysfs 的檔案時呼叫。temp1_input 是唯讀的，走不到這裡 */
static int learn_lm75_write(struct device *dev, enum hwmon_sensor_types type,
			    u32 attr, int channel, long val)
{
	struct i2c_client *client = dev_get_drvdata(dev);
	int reg = learn_lm75_reg(attr);

	if (reg < 0)
		return reg;

	return i2c_smbus_write_word_swapped(client, reg,
					    learn_lm75_mc_to_reg(val));
}

/* 每個檔案的權限。回 0 就是不要有這個檔案 */
static umode_t learn_lm75_is_visible(const void *data,
				     enum hwmon_sensor_types type,
				     u32 attr, int channel)
{
	switch (attr) {
	case hwmon_temp_input:
		return 0444;
	case hwmon_temp_max:
	case hwmon_temp_max_hyst:
		return 0644;
	default:
		return 0;
	}
}

static const struct hwmon_ops learn_lm75_ops = {
	.is_visible = learn_lm75_is_visible,
	.read = learn_lm75_read,
	.write = learn_lm75_write,
};

/* 有哪些檔案。只說有什麼，檔名和 sysfs 的那一套都由 hwmon 核心處理 */
static const struct hwmon_channel_info * const learn_lm75_info[] = {
	HWMON_CHANNEL_INFO(temp, HWMON_T_INPUT | HWMON_T_MAX | HWMON_T_MAX_HYST),
	NULL
};

static const struct hwmon_chip_info learn_lm75_chip = {
	.ops = &learn_lm75_ops,
	.info = learn_lm75_info,
};

/* kernel 找到配對的裝置時呼叫，一顆晶片一次 */
static int learn_lm75_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct device *hwmon;
	int conf, ret;

	if (!i2c_check_functionality(client->adapter, I2C_FUNC_SMBUS_BYTE_DATA |
				     I2C_FUNC_SMBUS_WORD_DATA))
		return -EOPNOTSUPP;

	/*
	 * device tree 說有，不代表真的有。先讀一次，沒有人回答就到此為止，
	 * 不要留下一個每次讀都失敗的感測器
	 */
	conf = i2c_smbus_read_byte_data(client, REG_CONF);
	if (conf < 0)
		return dev_err_probe(dev, conf, "the chip does not answer\n");

	/*
	 * 休眠中的話，讀到的會一直是睡著之前的溫度。叫醒之後等它量完一次，
	 * 不然第一次讀到的還是舊的。其他的設定不動
	 */
	if (conf & CONF_SHUTDOWN) {
		ret = i2c_smbus_write_byte_data(client, REG_CONF,
						conf & ~CONF_SHUTDOWN);
		if (ret)
			return dev_err_probe(dev, ret, "can't wake the chip up\n");
		msleep(CONVERSION_MS);
	}

	/*
	 * devm：裝置拿掉或驅動卸載時，kernel 會自動取消登記，所以沒有 remove()。
	 * 名稱不能用 client->name，那裡面有減號，hwmon 不准
	 */
	hwmon = devm_hwmon_device_register_with_info(dev, "learn_lm75", client,
						     &learn_lm75_chip, NULL);
	return PTR_ERR_OR_ZERO(hwmon);
}

/*
 * 這支驅動認得哪些裝置：上面是 device tree 寫的，下面是手動寫進 new_device 的。
 *
 * 逗號後面不能也叫 lm75。kernel 用 device tree 的 compatible 配對不到時，會只拿逗號後面的
 * 名稱再比一次，內建的驅動就會先拿走
 */
static const struct of_device_id learn_lm75_of_match[] = {
	{ .compatible = "poyilee1030,learn-lm75" },
	{ }
};
MODULE_DEVICE_TABLE(of, learn_lm75_of_match);

static const struct i2c_device_id learn_lm75_id[] = {
	{ "learn-lm75" },
	{ }
};
MODULE_DEVICE_TABLE(i2c, learn_lm75_id);

static struct i2c_driver learn_lm75_driver = {
	.driver = {
		.name = "learn-lm75",
		.of_match_table = learn_lm75_of_match,
	},
	.probe = learn_lm75_probe,
	.id_table = learn_lm75_id,
};
module_i2c_driver(learn_lm75_driver);

MODULE_DESCRIPTION("LM75 temperature sensor, written for learn-openbmc");
MODULE_AUTHOR("poyilee1030");
MODULE_LICENSE("GPL");
