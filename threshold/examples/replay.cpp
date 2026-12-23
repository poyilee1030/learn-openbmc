// 從標準輸入讀溫度，一行一個，印出警告什麼時候開始、什麼時候解除。
//
//   threshold-replay 門檻 HYSTERESIS < 溫度.txt
//   threshold-replay 設定... < 溫度.txt
//
// 第一種只有一個門檻，就是 WarningAlarmHigh。第二種一個參數是一個門檻，名稱和
// entity-manager 的 JSON 相同，用逗號隔開，不寫的就是沒有：
//
//   threshold-replay "Severity=0,Direction=greater than,Value=80,Hysteresis=2"
//
// 讀不到的時候寫 nan。結束碼：0 = 讀完了，1 = 函式庫不收這份設定，
// 2 = 用法或輸入有問題

#include "modern/threshold.hpp"

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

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

// 型別照 entity-manager 的做法：整數不帶小數點，負的是 int64，其他是 uint64，
// 太大放不進去的當小數
Value toValue(const std::string& text)
{
    const auto number = toNumber(text);
    if (!number)
    {
        return text;
    }
    constexpr double limit = 9e18; // int64 和 uint64 都放得下
    if (text.find_first_not_of("-0123456789") != std::string::npos ||
        std::abs(*number) > limit)
    {
        return *number;
    }
    if (*number < 0)
    {
        return static_cast<std::int64_t>(*number);
    }
    return static_cast<std::uint64_t>(*number);
}

// "Severity=0,Value=80" 變成 {Severity: 0, Value: 80}
std::optional<Config> toConfig(const std::string& text)
{
    Config config;
    std::istringstream items(text);
    std::string item;
    while (std::getline(items, item, ','))
    {
        const auto equal = item.find('=');
        if (equal == std::string::npos || equal == 0)
        {
            return std::nullopt;
        }
        config[item.substr(0, equal)] = toValue(item.substr(equal + 1));
    }
    return config;
}

std::optional<std::vector<Config>> toConfigs(
    const std::vector<std::string>& arguments)
{
    if (arguments.size() == 2)
    {
        const auto value = toNumber(arguments[0]);
        const auto hysteresis = toNumber(arguments[1]);
        if (value && hysteresis)
        {
            return {{{{"Severity", std::uint64_t{0}},
                      {"Direction", "greater than"},
                      {"Value", *value},
                      {"Hysteresis", *hysteresis}}}};
        }
    }
    std::vector<Config> configs;
    for (const auto& argument : arguments)
    {
        const auto config = toConfig(argument);
        if (!config)
        {
            return std::nullopt;
        }
        configs.push_back(*config);
    }
    return configs;
}

} // namespace

int main(int argc, char* argv[])
{
    const auto configs = toConfigs({argv + 1, argv + argc});
    if (!configs || configs->empty())
    {
        std::fputs("用法: threshold-replay 門檻 HYSTERESIS < 溫度.txt\n"
                   "      threshold-replay 設定... < 溫度.txt\n",
                   stderr);
        return 2;
    }

    int events = 0;
    std::string note; // callback 寫進來，印完這一行就清掉
    // events 和 note 用參考抓，因為 monitor 在它們之後才建立，會先消失
    const auto monitor =
        makeMonitor(*configs, [&events, &note](const Event& event) {
            ++events;
            note += "  " + alarmName(event.severity, event.direction) +
                    (event.asserted ? " 開始" : " 解除");
        });
    if (!monitor)
    {
        std::fputs("函式庫不收這份設定：門檻要是數字，HYSTERESIS 不能是負的，"
                   "同一個警告也只能設一次\n",
                   stderr);
        return 1;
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
