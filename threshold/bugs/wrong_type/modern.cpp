// 預期：執行時丟例外 | std::bad_variant_access
// variant 記得放的是整數，用 double 去拿就丟例外。

#include <cstdint>
#include <cstdio>
#include <variant>

int main()
{
    std::variant<std::int64_t, double> value = std::int64_t{80};
    std::printf("門檻是 %.1f 度\n", std::get<double>(value));
}
