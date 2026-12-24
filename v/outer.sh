echo '@@BLOCK 0'
sudo apt install gcc
cat > /tmp/try.c << 'END'
#include <stdio.h>
#include "convert.h"
int main(void)
{
	unsigned short reg[] = { 0x1900, 0xf580, 0xf5ff, 0x8000 };
	long mc[] = { 80249, 80250, -10250, 200000 };

	puts("reg        driver   unsigned   divide");
	for (int i = 0; i < 4; i++)
		printf("0x%04x  %9ld  %9ld  %7d\n", reg[i], learn_lm75_reg_to_mc(reg[i]),
		       (reg[i] >> 7) * 500L, (short)reg[i] / 128 * 500);
	puts("write      reg      read back  no clamp");
	for (int i = 0; i < 4; i++)
		printf("%-9ld  0x%04x   %9ld  %8ld\n", mc[i], learn_lm75_mc_to_reg(mc[i]),
		       learn_lm75_reg_to_mc(learn_lm75_mc_to_reg(mc[i])),
		       learn_lm75_reg_to_mc(DIV_ROUND_CLOSEST(mc[i], 500) * 128));
	return 0;
}
END
gcc -Ilearn-lm75 -Ilearn-lm75/test /tmp/try.c -o /tmp/try && /tmp/try
echo "@@EXIT $?"
echo '@@BLOCK 1'
sudo apt install make kmod linux-headers-$(uname -r)
make -C learn-lm75 2>&1 | grep -E 'CC|LD|error'
modinfo learn-lm75/learn-lm75.ko | grep -E 'license|alias|name|vermagic'
make -C learn-lm75 clean > /dev/null
echo "@@EXIT $?"
echo '@@BLOCK 2'
sudo apt install qemu-system-arm sshpass curl
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn-lm75.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
