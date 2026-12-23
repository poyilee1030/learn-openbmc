// 從標準輸入讀溫度，一行一個，印出警告什麼時候開始、什麼時候解除。
//
//   threshold-replay 門檻 HYSTERESIS < 溫度.txt
//
// 讀不到的時候寫 nan。結束碼：0 = 讀完了，2 = 用法或輸入有問題

#include "modern/threshold.hpp"

#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <optional>
#include <string>

using namespace threshold::modern;

namespace
{

std::optional<double> toNumber(const std::string& text)
{
    char* end = nullptr;
    const double number = std::strtod(text.c_str(), &end);
    if (text.empty() || *end != '\0')
    {
        return std::nullopt;
    }
    return number;
}

} // namespace

int main(int argc, char* argv[])
{
    const auto value = argc == 3 ? toNumber(argv[1]) : std::nullopt;
    const auto hysteresis = argc == 3 ? toNumber(argv[2]) : std::nullopt;
    if (!value || !hysteresis)
    {
        std::fputs("用法: threshold-replay 門檻 HYSTERESIS < 溫度.txt\n",
                   stderr);
        return 2;
    }

    int events = 0;
    std::string note; // callback 寫進來，印完這一行就清掉
    // events 和 note 用參考抓，因為 monitor 在它們之後才建立，會先消失
    const auto monitor = makeMonitor(
        {{{"Severity", std::uint64_t{0}},
          {"Direction", "greater than"},
          {"Value", *value},
          {"Hysteresis", *hysteresis}}},
        [&events, &note](const Event& event) {
            ++events;
            note = "  " + alarmName(event.severity, event.direction) +
                   (event.asserted ? " 開始" : " 解除");
        });
    if (!monitor)
    {
        std::fputs("門檻要是數字，HYSTERESIS 不能是負的\n", stderr);
        return 2;
    }

    std::string line;
    while (std::getline(std::cin, line))
    {
        const auto reading = toNumber(line);
        if (!reading)
        {
            std::fprintf(stderr, "不是數字: %s\n", line.c_str());
            return 2;
        }
        monitor->update(*reading);
        // 照輸入的樣子印。四捨五入的話，79.96 會看起來像 80.0
        std::printf("%6s%s\n", line.c_str(), note.c_str());
        note.clear();
    }
    std::printf("共 %d 個事件\n", events);
}
