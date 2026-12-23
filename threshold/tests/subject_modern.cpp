// 讓測試能操作現代版

#include "modern/threshold.hpp"
#include "subject.hpp"

#include <utility>

namespace subject
{
namespace
{

using namespace threshold::modern;

class ModernMonitor : public subject::Monitor
{
  public:
    void update(double reading) override
    {
        monitor->update(reading);
    }

    bool isAsserted(int severity, bool high) const override
    {
        return monitor->isAsserted(static_cast<Severity>(severity),
                                   high ? Direction::high : Direction::low);
    }

    std::unique_ptr<threshold::modern::Monitor> monitor;
};

} // namespace

std::unique_ptr<Monitor> createModern(
    const std::vector<subject::Config>& configs, bool listen)
{
    std::vector<threshold::modern::Config> converted;
    for (const auto& config : configs)
    {
        converted.emplace_back(config.begin(), config.end());
    }

    auto result = std::make_unique<ModernMonitor>();
    threshold::modern::Monitor::Callback callback;
    if (listen)
    {
        // self 指向的物件擁有 monitor，所以一定比這個 lambda 活得久
        callback = [self = result.get()](
                       const threshold::modern::Event& event) {
            self->events.push_back({alarmName(event.severity, event.direction),
                                    event.asserted, event.reading});
        };
    }
    result->monitor = makeMonitor(converted, std::move(callback));
    if (!result->monitor)
    {
        return nullptr;
    }
    return result;
}

} // namespace subject
