#include "threshold.hpp"

#include <math.h>
#include <string.h>

namespace threshold
{
namespace classic
{

namespace
{

// 順序要和 enum Severity 一致。少寫一個，編譯照樣會過，那一格是空指標
const char* const severityNames[severityCount] = {
    "Warning", "Critical", "PerformanceLoss", "SoftShutdown", "HardShutdown"};

// 找不到時回傳 NULL
const ConfigValue* find(const Config& config, const char* key)
{
    for (size_t i = 0; i < config.count; ++i)
    {
        // C 字串不能用 == 比，那是比位址
        if (strcmp(config.entries[i].key, key) == 0)
        {
            return &config.entries[i].value;
        }
    }
    return NULL;
}

// value 可以是 NULL。不是有限的數字時回傳 false，*result 不變
bool readNumber(const ConfigValue* value, double* result)
{
    if (value == NULL)
    {
        return false;
    }

    double number = 0;
    // kind 說放的是哪一個，就只能讀那一個成員
    switch (value->kind)
    {
        case ConfigValue::kindSigned:
            number = static_cast<double>(value->signedNumber);
            break;
        case ConfigValue::kindUnsigned:
            number = static_cast<double>(value->unsignedNumber);
            break;
        case ConfigValue::kindReal:
            number = value->real;
            break;
        case ConfigValue::kindText:
            return false;
    }

    if (!isfinite(number)) // NaN 和無限大
    {
        return false;
    }
    *result = number;
    return true;
}

// 餵進一個讀值之後，警告應該是什麼狀態。
// 規則和 dbus-sensors 的 checkThresholds() 相同：越過門檻馬上警告，
// 要退回超過 hysteresis 才解除。中間那一段維持原狀，讀值在門檻附近
// 抖動時才不會一直切換。NaN 和任何數字比都是 false，所以也是維持原狀。
bool nextState(const Threshold& threshold, bool asserted, double reading)
{
    if (threshold.direction == directionHigh)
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

} // namespace

std::string alarmName(Severity severity, Direction direction)
{
    std::string name = severityNames[severity];
    name += direction == directionHigh ? "AlarmHigh" : "AlarmLow";
    return name;
}

bool parseThreshold(const Config& config, Threshold* result)
{
    double severity = 0;
    if (!readNumber(find(config, "Severity"), &severity) || severity < 0 ||
        severity >= severityCount || severity != floor(severity))
    {
        return false;
    }

    // entity-manager 用這兩句話表示方向
    const ConfigValue* direction = find(config, "Direction");
    if (direction == NULL || direction->kind != ConfigValue::kindText)
    {
        return false;
    }
    const bool high = strcmp(direction->text, "greater than") == 0;
    if (!high && strcmp(direction->text, "less than") != 0)
    {
        return false;
    }

    double value = 0;
    if (!readNumber(find(config, "Value"), &value))
    {
        return false;
    }

    // 可以不寫，不寫就是 0。寫了就要是對的
    double hysteresis = 0;
    const ConfigValue* hysteresisValue = find(config, "Hysteresis");
    if (hysteresisValue != NULL &&
        (!readNumber(hysteresisValue, &hysteresis) || hysteresis < 0))
    {
        return false;
    }

    result->severity = static_cast<Severity>(static_cast<int>(severity));
    result->direction = high ? directionHigh : directionLow;
    result->value = value;
    result->hysteresis = hysteresis;
    return true;
}

Monitor::Monitor(size_t alarmCount, Callback eventCallback,
                 void* eventContext) :
    alarms(new Alarm[alarmCount]), count(alarmCount), callback(eventCallback),
    context(eventContext)
{}

Monitor::~Monitor()
{
    delete[] alarms; // new[] 要配 delete[]，寫成 delete 是未定義行為
}

void Monitor::update(double reading)
{
    for (size_t i = 0; i < count; ++i)
    {
        Alarm& alarm = alarms[i];
        const bool asserted =
            nextState(alarm.threshold, alarm.asserted, reading);
        if (asserted == alarm.asserted)
        {
            continue;
        }
        // 先改狀態再通知，callback 裡呼叫 isAsserted() 才會看到新的
        alarm.asserted = asserted;
        if (callback != NULL)
        {
            const Event event = {alarm.threshold.severity,
                                 alarm.threshold.direction, asserted, reading};
            callback(event, context);
        }
    }
}

bool Monitor::isAsserted(Severity severity, Direction direction) const
{
    for (size_t i = 0; i < count; ++i)
    {
        if (alarms[i].threshold.severity == severity &&
            alarms[i].threshold.direction == direction)
        {
            return alarms[i].asserted;
        }
    }
    return false; // 沒設這個門檻，就不會有這個警告
}

Monitor* createMonitor(const Config* configs, size_t count, Callback callback,
                       void* context)
{
    Monitor* monitor = new Monitor(count, callback, context);
    for (size_t i = 0; i < count; ++i)
    {
        Threshold threshold;
        if (!parseThreshold(configs[i], &threshold))
        {
            delete monitor; // 每一條提早離開的路都要記得
            return NULL;
        }
        // 同一個警告只能有一個門檻，不然會一個說有、一個說沒有
        for (size_t j = 0; j < i; ++j)
        {
            const Threshold& other = monitor->alarms[j].threshold;
            if (other.severity == threshold.severity &&
                other.direction == threshold.direction)
            {
                delete monitor; // 這裡也是
                return NULL;
            }
        }
        monitor->alarms[i].threshold = threshold;
        monitor->alarms[i].asserted = false;
    }
    return monitor;
}

} // namespace classic
} // namespace threshold
