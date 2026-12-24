# 只要加上這個 layer，image 裡就有它。拿掉 layer，image 就回到原來的樣子
OBMC_IMAGE_EXTRA_INSTALL:append = " boot-counter"
# Step 14 的驅動，只有 evb-ast2600 有那顆晶片。裝了不代表會用：要 device tree 的型號是它，才會載入
OBMC_IMAGE_EXTRA_INSTALL:append:evb-ast2600 = " learn-lm75"
