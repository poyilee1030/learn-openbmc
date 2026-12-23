// 讓測試能操作經典版：把 std::map 轉成經典版要的指標和陣列

#include "classic/threshold.hpp"
#include "subject.hpp"

namespace subject
{
namespace
{

using namespace threshold::classic;

ConfigValue toClassic(const Value& value)
{
    ConfigValue result{};
    if (const auto* text = std::get_if<std::string>(&value))
    {
        result.kind = ConfigValue::kindText;
        result.text = text->c_str();
    }
    else if (const auto* number = std::get_if<std::int64_t>(&value))
    {
        result.kind = ConfigValue::kindSigned;
        result.signedNumber = *number;
    }
    else if (const auto* number = std::get_if<std::uint64_t>(&value))
    {
        result.kind = ConfigValue::kindUnsigned;
        result.unsignedNumber = *number;
    }
    else
    {
        result.kind = ConfigValue::kindReal;
        result.real = std::get<double>(value);
    }
    return result;
}

class ClassicMonitor : public subject::Monitor
{
  public:
    ~ClassicMonitor() override
    {
        delete monitor;
    }

    void update(double reading) override
    {
        monitor->update(reading);
    }

    bool isAsserted(int severity, bool high) const override
    {
        return monitor->isAsserted(static_cast<Severity>(severity),
                                   high ? directionHigh : directionLow);
    }

    static void onEvent(const threshold::classic::Event& event, void* context)
    {
        auto* self = static_cast<ClassicMonitor*>(context);
        self->events.push_back({alarmName(event.severity, event.direction),
                                event.asserted, event.reading});
    }

    threshold::classic::Monitor* monitor = nullptr;
};

} // namespace

std::unique_ptr<Monitor> createClassic(
    const std::vector<subject::Config>& configs, bool listen)
{
    std::vector<std::vector<ConfigEntry>> entries;
    for (const auto& config : configs)
    {
        auto& row = entries.emplace_back();
        for (const auto& [key, value] : config)
        {
            row.push_back({key.c_str(), toClassic(value)});
        }
    }
    std::vector<threshold::classic::Config> pointers;
    for (const auto& row : entries)
    {
        pointers.push_back({row.data(), row.size()});
    }

    auto result = std::make_unique<ClassicMonitor>();
    result->monitor =
        createMonitor(pointers.data(), pointers.size(),
                      listen ? ClassicMonitor::onEvent : nullptr, result.get());
    if (result->monitor == nullptr)
    {
        return nullptr;
    }
    return result;
}

} // namespace subject
