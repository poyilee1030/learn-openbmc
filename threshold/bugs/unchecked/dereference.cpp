// 預期：沒有人發現 | 門檻是 80.0 度
// 現代版照樣寫得出來的 bug：不問有沒有值，直接用 * 拿。
// 這是未定義行為，這裡剛好拿到清掉之前的舊值。改用 .value() 就會丟例外。

#include <cstdio>
#include <optional>

int main()
{
    std::optional<double> threshold = 80;
    threshold.reset(); // 門檻被拿掉了
    std::printf("門檻是 %.1f 度\n", *threshold);
}
