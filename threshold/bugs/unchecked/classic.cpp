// 預期：沒有人發現 | 25 度就警告
// 設定少了 Value，parse 回傳 false，但沒有人看回傳值。
// 門檻停在初始值 0，所以室溫也會警告。

#include <cstdio>

bool parseThreshold(const char* config, double* result)
{
    return std::sscanf(config, "Value=%lf", result) == 1;
}

int main()
{
    double threshold = 0;
    parseThreshold("Severity=1", &threshold);
    if (25 >= threshold)
    {
        std::puts("25 度就警告");
    }
}
