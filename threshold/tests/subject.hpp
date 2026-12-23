#pragma once

// 測試和兩個版本之間的共同介面。
// 經典版吃指標和陣列，現代版吃 std::map 和 std::function，寫法完全不同。
// 測試只認得這裡的型別，所以同一份測試能原封不動地跑在兩個版本上。

#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <variant>
#include <vector>

namespace subject
{

// 一份門檻設定，欄位名稱和 entity-manager 的 JSON 一樣
using Value = std::variant<std::string, std::int64_t, std::uint64_t, double>;
using Config = std::map<std::string, Value>;

struct Event
{
    std::string alarm; // 例如 "WarningAlarmHigh"，和 D-Bus 的 property 同名
    bool asserted;
    double reading;

    bool operator==(const Event&) const = default;
};

class Monitor
{
  public:
    virtual ~Monitor() = default;
    virtual void update(double reading) = 0;
    virtual bool isAsserted(int severity, bool high) const = 0;

    std::vector<Event> events;
};

struct Version
{
    std::string name;
    // 設定有問題時回傳 nullptr。listen 是 false 時不給 callback
    std::function<std::unique_ptr<Monitor>(const std::vector<Config>&,
                                           bool listen)>
        create;
};

std::vector<Version> versions();

std::unique_ptr<Monitor> createClassic(const std::vector<Config>& configs,
                                       bool listen);
std::unique_ptr<Monitor> createModern(const std::vector<Config>& configs,
                                      bool listen);

} // namespace subject
