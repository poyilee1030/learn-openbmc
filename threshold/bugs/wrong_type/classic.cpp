// 預期：沒有人發現 | 門檻是 0.0 度
// 設定檔寫的是整數 80，程式卻從 union 讀 double。
// ASan 和 UBSan 都不會說話，只會得到一個很小的錯誤數字。

#include <cstdint>
#include <cstdio>

union Value
{
    std::int64_t integer;
    double real;
};

int main()
{
    Value value;
    value.integer = 80;
    std::printf("門檻是 %.1f 度\n", value.real);
}
