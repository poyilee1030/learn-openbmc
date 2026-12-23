#pragma once

// 現代版（C++23）：和經典版做一樣的事，規矩改由型別來守。
// 整個版本沒有 new、delete、union 和 void*。

#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <variant>
#include <vector>

namespace threshold::modern
{

// enum class 不會自己變成整數，用的時候要寫 Severity::warning。
// 數值和 dbus-sensors 設定檔的 Severity 一樣
enum class Severity : std::uint8_t
{
    warning,
    critical,
    performanceLoss,
    softShutdown,
    hardShutdown
};

enum class Direction : std::uint8_t
{
    high, // 太高時警告
    low   // 太低時警告
};

struct Threshold
{
    Severity severity;
    Direction direction;
    double value;
    double hysteresis = 0; // 要離開 value 多遠才解除警告
};

// 設定檔裡的一個值。variant 自己記得現在放的是哪一種，
// 拿錯型別會編不過或丟例外，不會得到沒有意義的數字。
using Value = std::variant<std::string, std::int64_t, std::uint64_t, double>;

// std::less<> 讓 find() 直接拿字面字串來找，不用先做一個 std::string
using Config = std::map<std::string, Value, std::less<>>;

// 餵進一個讀值之後，警告應該是什麼狀態。
// 規則和 dbus-sensors 的 checkThresholds() 相同：越過門檻馬上警告，
// 要退回超過 hysteresis 才解除。中間那一段維持原狀，讀值在門檻附近
// 抖動時才不會一直切換。NaN 和任何數字比都是 false，所以也是維持原狀。
//
// constexpr：參數在編譯時就知道的話，編譯器可以當場算出答案。
// threshold.cpp 用它把規則寫成 static_assert，規則改壞了就編不過。
constexpr bool nextState(const Threshold& threshold, bool asserted,
                         double reading)
{
    if (threshold.direction == Direction::high)
    {
        if (reading >= threshold.value)
        {
            return true;
        }
        if (reading < threshold.value - threshold.hysteresis)
        {
            return false;
        }
    }
    else
    {
        if (reading <= threshold.value)
        {
            return true;
        }
        if (reading > threshold.value + threshold.hysteresis)
        {
            return false;
        }
    }
    return asserted;
}

// 讀出一份設定。回傳值不是 Threshold，而是「可能有 Threshold」，
// 呼叫者沒辦法不小心把失敗當成功來用。
std::optional<Threshold> parseThreshold(const Config& config);

// 例如 "WarningAlarmHigh"，和 D-Bus 上的 property 同名
std::string alarmName(Severity severity, Direction direction);

struct Event
{
    Severity severity;
    Direction direction;
    bool asserted; // true 是開始警告，false 是解除
    double reading;
};

class Monitor
{
  public:
    // 任何收 const Event& 的東西都能放進來：函式、lambda，都可以。
    // lambda 自己帶著需要的資料，不用 void*
    using Callback = std::function<void(const Event&)>;

    Monitor(const std::vector<Threshold>& thresholds, Callback eventCallback);

    // 成員都會自己清理，所以不用寫解構子，複製也不會出錯。
    // 這裡禁止複製是因為意義不對：一顆感測器有兩個 Monitor，
    // 每個事件就會通知兩次。
    Monitor(const Monitor&) = delete;
    Monitor& operator=(const Monitor&) = delete;

    // 餵一個讀值，警告狀態有變時呼叫 callback
    void update(double reading);

    bool isAsserted(Severity severity, Direction direction) const;

  private:
    struct Alarm
    {
        Threshold threshold;
        bool asserted = false;
    };

    std::vector<Alarm> alarms;
    Callback callback; // 可以是空的
};

// 任何一份設定有問題，或兩份設定指的是同一個警告，就回傳空的 unique_ptr。
// 回傳型別就說明了誰擁有它：拿到的人。他離開時會自動 delete。
std::unique_ptr<Monitor> makeMonitor(const std::vector<Config>& configs,
                                     Monitor::Callback callback);

} // namespace threshold::modern
