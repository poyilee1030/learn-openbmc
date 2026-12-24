# SPDX-License-Identifier: GPL-2.0-only
# 不在 kernel 原始碼裡的 module：用 kernel 自己的 Makefile 編，這裡只說要編哪一個檔案。
# recipe 會給 KERNEL_SRC。不給的話用這台電腦的 kernel，只能看編不編得過，放不進 BMC。
obj-m := learn-lm75.o

KERNEL_SRC ?= /lib/modules/$(shell uname -r)/build

all:
	$(MAKE) -C $(KERNEL_SRC) M=$(CURDIR)

modules_install:
	$(MAKE) -C $(KERNEL_SRC) M=$(CURDIR) modules_install

clean:
	$(MAKE) -C $(KERNEL_SRC) M=$(CURDIR) clean
