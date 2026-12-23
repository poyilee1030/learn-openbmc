// 預期：執行時被 ASan 抓到 | heap-use-after-free
// 現代版照樣寫得出來的 bug：string_view 只記得字串在哪裡，不擁有它。
// 函式回傳的暫時字串在分號就消失了，name 指到的是已經還回去的記憶體。

#include <cstdio>
#include <string>
#include <string_view>

std::string sensorName()
{
    return "CPU Temperature Sensor 0";
}

int main()
{
    const std::string_view name = sensorName();
    std::printf("%c\n", name[0]);
}
