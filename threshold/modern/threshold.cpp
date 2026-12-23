#include "threshold.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <string_view>
#include <type_traits>
#include <utility>

namespace threshold::modern
{

namespace
{

// 順序要和 enum class Severity 一致
constexpr std::array<std::string_view, 5> severityNames{
    "Warning", "Critical", "PerformanceLoss", "SoftShutdown", "HardShutdown"};

// 上限 80、hysteresis 2 的三個關鍵點。這三行不產生任何執行碼，
// 規則改壞了會編不過，不用等到跑測試。
constexpr Threshold example{.severity = Severity::warning,
                            .direction = Direction::high,
                            .value = 80,
                            .hysteresis = 2};
static_assert(nextState(example, false, 80)); // 剛好到就警告
static_assert(nextState(example, true, 78));  // 剛好 78 還沒解除
static_assert(!nextState(example, true, 77)); // 再低才解除

// 找不到、不是數字、不是有限的數字，都回傳 nullopt（沒有值）
std::optional<double> readNumber(const Config& config, std::string_view key)
{
    const auto found = config.find(key);
    if (found == config.end())
    {
        return std::nullopt;
    }

    // visit 看 variant 現在放的是哪一種，用那個型別呼叫這個 lambda。
    // 參數寫 auto，所以編譯器會替四種型別各產生一份，就是一個 template。
    // if constexpr 在編譯時選邊：文字那一份只有 return nullopt，
    // 不會因為「std::string 不能轉成 double」而編不過。
    const std::optional<double> number = std::visit(
        [](const auto& value) -> std::optional<double> {
            using T = std::decay_t<decltype(value)>;
            if constexpr (std::is_arithmetic_v<T>)
            {
                return static_cast<double>(value);
            }
            else
            {
                return std::nullopt;
            }
        },
        found->second);

    if (number && !std::isfinite(*number)) // NaN 和無限大
    {
        return std::nullopt;
    }
    return number;
}

// string_view 只是「指到別人的字串」的指標加長度，不複製內容。
// 當參數很適合；存起來就要小心，原本的字串可能先不見。
std::optional<Direction> toDirection(std::string_view text)
{
    // entity-manager 用這兩句話表示方向
    if (text == "greater than")
    {
        return Direction::high;
    }
    if (text == "less than")
    {
        return Direction::low;
    }
    return std::nullopt;
}

} // namespace

std::string alarmName(Severity severity, Direction direction)
{
    std::string name{severityNames.at(std::to_underlying(severity))};
    name += direction == Direction::high ? "AlarmHigh" : "AlarmLow";
    return name;
}

std::optional<Threshold> parseThreshold(const Config& config)
{
    const auto severity = readNumber(config, "Severity");
    if (!severity || *severity < 0 || *severity >= severityNames.size() ||
        *severity != std::floor(*severity))
    {
        return std::nullopt;
    }

    const auto found = config.find("Direction");
    if (found == config.end())
    {
        return std::nullopt;
    }
    // get_if：放的是文字就給指標，不是就給 nullptr
    const auto* text = std::get_if<std::string>(&found->second);
    const auto direction = text ? toDirection(*text) : std::nullopt;
    if (!direction)
    {
        return std::nullopt;
    }

    const auto value = readNumber(config, "Value");
    if (!value)
    {
        return std::nullopt;
    }

    // 可以不寫，不寫就是 0。寫了就要是對的
    double hysteresis = 0;
    if (config.contains("Hysteresis"))
    {
        const auto number = readNumber(config, "Hysteresis");
        if (!number || *number < 0)
        {
            return std::nullopt;
        }
        hysteresis = *number;
    }

    return Threshold{.severity = static_cast<Severity>(*severity),
                     .direction = *direction,
                     .value = *value,
                     .hysteresis = hysteresis};
}

// callback 是傳值進來的，所以這裡已經有自己的一份，用 move 搬進成員就好
Monitor::Monitor(const std::vector<Threshold>& thresholds,
                 Callback eventCallback) : callback(std::move(eventCallback))
{
    for (const auto& threshold : thresholds)
    {
        alarms.push_back({.threshold = threshold});
    }
}

void Monitor::update(double reading)
{
    // structured binding：把 Alarm 的兩個成員直接取名字。
    // 要寫 auto&，寫成 auto 會改到複本
    for (auto& [threshold, asserted] : alarms)
    {
        const bool next = nextState(threshold, asserted, reading);
        if (next == asserted)
        {
            continue;
        }
        // 先改狀態再通知，callback 裡呼叫 isAsserted() 才會看到新的
        asserted = next;
        if (callback)
        {
            callback({.severity = threshold.severity,
                      .direction = threshold.direction,
                      .asserted = next,
                      .reading = reading});
        }
    }
}

bool Monitor::isAsserted(Severity severity, Direction direction) const
{
    // 沒設這個門檻，就不會有這個警告
    return std::ranges::any_of(alarms, [&](const Alarm& alarm) {
        return alarm.threshold.severity == severity &&
               alarm.threshold.direction == direction && alarm.asserted;
    });
}

std::unique_ptr<Monitor> makeMonitor(const std::vector<Config>& configs,
                                     Monitor::Callback callback)
{
    std::vector<Threshold> thresholds;
    for (const auto& config : configs)
    {
        const auto threshold = parseThreshold(config);
        if (!threshold)
        {
            return nullptr; // thresholds 會自己清掉，不用記得做什麼
        }
        // 同一個警告只能有一個門檻，不然會一個說有、一個說沒有。
        // [&] 用參考抓外面的變數。any_of 用完就丟，所以這裡是安全的
        if (std::ranges::any_of(thresholds, [&](const Threshold& other) {
                return other.severity == threshold->severity &&
                       other.direction == threshold->direction;
            }))
        {
            return nullptr;
        }
        thresholds.push_back(*threshold);
    }
    return std::make_unique<Monitor>(thresholds, std::move(callback));
}

} // namespace threshold::modern
