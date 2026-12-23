#pragma once

// 經典版（C++98）：用原始指標、union 和 void*，資源都由自己管。
// 每個地方都照規矩寫，所以是對的；重點是有多少規矩要靠人記得。

#include <stddef.h>
#include <stdint.h>

#include <string>

namespace threshold
{
namespace classic
{

// 數值和 dbus-sensors 設定檔的 Severity 一樣
enum Severity
{
    severityWarning,
    severityCritical,
    severityPerformanceLoss,
    severitySoftShutdown,
    severityHardShutdown,
    severityCount // 不是等級，用來檢查範圍
};

enum Direction
{
    directionHigh, // 太高時警告
    directionLow   // 太低時警告
};

struct Threshold
{
    Severity severity;
    Direction direction;
    double value;
    double hysteresis; // 要離開 value 多遠才解除警告
};

// 設定檔裡的一個值，可能是文字，也可能是三種數字之一。
// union 的四個成員共用同一塊記憶體，現在放的是哪一個，只有 kind 知道。
// 讀錯成員不會有錯誤訊息，只會得到沒有意義的數字。
struct ConfigValue
{
    enum Kind
    {
        kindText,
        kindSigned,
        kindUnsigned,
        kindReal
    };

    Kind kind;
    union
    {
        const char* text;
        int64_t signedNumber;
        uint64_t unsignedNumber;
        double real;
    };
};

struct ConfigEntry
{
    const char* key;
    ConfigValue value;
};

// 一份門檻設定。entries 指向呼叫者的陣列，這裡不擁有它
struct Config
{
    const ConfigEntry* entries;
    size_t count;
};

// 讀出一份設定。成功時寫進 *result 並回傳 true。
// 失敗時回傳 false，*result 不變，所以呼叫者一定要檢查回傳值。
bool parseThreshold(const Config& config, Threshold* result);

// 例如 "WarningAlarmHigh"，和 D-Bus 上的 property 同名
std::string alarmName(Severity severity, Direction direction);

struct Event
{
    Severity severity;
    Direction direction;
    bool asserted; // true 是開始警告，false 是解除
    double reading;
};

// C++98 沒有 lambda。callback 需要的資料用 void* 帶進去，
// 進去之後要自己轉回原本的型別，轉錯了編譯器不會知道。
typedef void (*Callback)(const Event& event, void* context);

class Monitor
{
  public:
    ~Monitor();

    // 餵一個讀值，警告狀態有變時呼叫 callback
    void update(double reading);

    bool isAsserted(Severity severity, Direction direction) const;

  private:
    struct Alarm
    {
        Threshold threshold;
        bool asserted;
    };

    // 建構完 alarms 還沒有內容，只給 createMonitor() 用
    Monitor(size_t count, Callback callback, void* context);

    // 宣告成 private 而且不實作，才不會有人複製它。
    // 不寫這兩行，編譯器會自動產生「把指標抄過去」的版本，
    // 兩個物件就會 delete 同一塊記憶體。
    Monitor(const Monitor&);
    Monitor& operator=(const Monitor&);

    Alarm* alarms;     // 自己 new 出來的，由解構子 delete[]
    size_t count;
    Callback callback; // 可以是 NULL
    void* context;     // 由呼叫者保證在 Monitor 活著時有效

    friend Monitor* createMonitor(const Config* configs, size_t count,
                                  Callback callback, void* context);
};

// 任何一份設定有問題，或兩份設定指的是同一個警告，就回傳 NULL。
// 成功時回傳 new 出來的物件，呼叫者用完要 delete。
Monitor* createMonitor(const Config* configs, size_t count, Callback callback,
                       void* context);

} // namespace classic
} // namespace threshold
