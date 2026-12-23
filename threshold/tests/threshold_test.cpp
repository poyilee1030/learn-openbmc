// 門檻判斷的規格。每一條都會在 versions() 列出的每個版本上各跑一次。
//
// 判斷規則照 dbus-sensors 的 Thresholds.cpp（9cbe163）寫，不是照自己的實作寫：
//   上限：reading >= value 時警告，reading < value - hysteresis 時解除
//   下限：reading <= value 時警告，reading > value + hysteresis 時解除
//   在兩者之間，或讀不到（NaN）時，維持原狀

#include "subject.hpp"

#include <algorithm>
#include <limits>
#include <optional>
#include <random>

#include <gtest/gtest.h>

using subject::Config;
using subject::Event;

namespace
{

constexpr double nan = std::numeric_limits<double>::quiet_NaN();
constexpr double infinity = std::numeric_limits<double>::infinity();

Config limit(std::uint64_t severity, const std::string& direction, double value,
             std::optional<double> hysteresis = std::nullopt)
{
    Config config{
        {"Severity", severity}, {"Direction", direction}, {"Value", value}};
    if (hysteresis)
    {
        config["Hysteresis"] = *hysteresis;
    }
    return config;
}

Config high(double value, std::optional<double> hysteresis = std::nullopt)
{
    return limit(0, "greater than", value, hysteresis);
}

Config low(double value, std::optional<double> hysteresis = std::nullopt)
{
    return limit(0, "less than", value, hysteresis);
}

class ThresholdTest : public testing::TestWithParam<subject::Version>
{
  protected:
    static std::unique_ptr<subject::Monitor> create(
        const std::vector<Config>& configs, bool listen = true)
    {
        return GetParam().create(configs, listen);
    }

    // 餵一串讀值，回傳發生過的事件
    static std::vector<Event> feed(const std::vector<Config>& configs,
                                   const std::vector<double>& readings)
    {
        auto monitor = create(configs);
        if (!monitor)
        {
            ADD_FAILURE() << "設定應該要被接受";
            return {};
        }
        for (double reading : readings)
        {
            monitor->update(reading);
        }
        return monitor->events;
    }
};

using Events = std::vector<Event>;

// --- 上限 ---

TEST_P(ThresholdTest, HighAssertsExactlyAtTheLimit)
{
    EXPECT_EQ(feed({high(80)}, {79.9, 80}),
              (Events{{"WarningAlarmHigh", true, 80}}));
}

TEST_P(ThresholdTest, HighStaysAssertedInsideHysteresis)
{
    // 80 - 2 = 78。剛好 78 還不算離開，要更低才解除
    EXPECT_EQ(feed({high(80, 2)}, {81, 79, 78}),
              (Events{{"WarningAlarmHigh", true, 81}}));
}

TEST_P(ThresholdTest, HighClearsBelowHysteresis)
{
    EXPECT_EQ(feed({high(80, 2)}, {81, 77.9}),
              (Events{{"WarningAlarmHigh", true, 81},
                      {"WarningAlarmHigh", false, 77.9}}));
}

TEST_P(ThresholdTest, HysteresisDoesNotAssertEarly)
{
    // hysteresis 只管解除。從下面上來，到 80 才警告，不是到 78
    EXPECT_EQ(feed({high(80, 2)}, {70, 78, 79.9}), Events{});
}

// --- 下限，方向全部相反 ---

TEST_P(ThresholdTest, LowAssertsExactlyAtTheLimit)
{
    EXPECT_EQ(feed({low(10)}, {10.1, 10}),
              (Events{{"WarningAlarmLow", true, 10}}));
}

TEST_P(ThresholdTest, LowStaysAssertedInsideHysteresis)
{
    EXPECT_EQ(feed({low(10, 2)}, {9, 11, 12}),
              (Events{{"WarningAlarmLow", true, 9}}));
}

TEST_P(ThresholdTest, LowClearsAboveHysteresis)
{
    EXPECT_EQ(feed({low(10, 2)}, {9, 12.1}),
              (Events{{"WarningAlarmLow", true, 9},
                      {"WarningAlarmLow", false, 12.1}}));
}

// --- hysteresis 的用處 ---

TEST_P(ThresholdTest, NoiseMakesOneEventWithHysteresisAndManyWithout)
{
    const std::vector<double> noise{79.8, 80.1, 79.7, 80.2, 79.9, 80.0, 79.6};

    EXPECT_EQ(feed({high(80, 2)}, noise).size(), 1U);
    EXPECT_EQ(feed({high(80)}, noise).size(), 6U);
}

// --- 讀不到的時候 ---

TEST_P(ThresholdTest, NanKeepsTheState)
{
    EXPECT_EQ(feed({high(80), low(10)}, {nan}), Events{});
    EXPECT_EQ(feed({high(80), low(10)}, {90, nan, 90}),
              (Events{{"WarningAlarmHigh", true, 90}}));
}

TEST_P(ThresholdTest, InfinityIsJustAVeryLargeReading)
{
    EXPECT_EQ(feed({high(80), low(10)}, {infinity}),
              (Events{{"WarningAlarmHigh", true, infinity}}));
}

// --- 一顆感測器有好幾個門檻 ---

TEST_P(ThresholdTest, LimitsAreIndependentAndReportedInOrder)
{
    const std::vector<Config> configs{
        limit(0, "greater than", 80, 2), limit(1, "greater than", 90, 2),
        limit(0, "less than", 10, 2), limit(1, "less than", 0, 2)};

    EXPECT_EQ(feed(configs, {95, 85, -5, 50}),
              (Events{{"WarningAlarmHigh", true, 95},
                      {"CriticalAlarmHigh", true, 95},
                      {"CriticalAlarmHigh", false, 85},
                      {"WarningAlarmHigh", false, -5},
                      {"WarningAlarmLow", true, -5},
                      {"CriticalAlarmLow", true, -5},
                      {"WarningAlarmLow", false, 50},
                      {"CriticalAlarmLow", false, 50}}));
}

TEST_P(ThresholdTest, IsAssertedTellsTheCurrentState)
{
    auto monitor = create({high(80, 2), limit(1, "greater than", 90)});
    ASSERT_NE(monitor, nullptr);
    EXPECT_FALSE(monitor->isAsserted(0, true));

    monitor->update(85);
    EXPECT_TRUE(monitor->isAsserted(0, true));
    EXPECT_FALSE(monitor->isAsserted(1, true));
    EXPECT_FALSE(monitor->isAsserted(0, false)); // 沒設下限，就不會有警告

    monitor->update(70);
    EXPECT_FALSE(monitor->isAsserted(0, true));
}

TEST_P(ThresholdTest, WorksWithoutACallback)
{
    auto monitor = create({high(80)}, false);
    ASSERT_NE(monitor, nullptr);
    monitor->update(85);
    EXPECT_TRUE(monitor->isAsserted(0, true));
}

TEST_P(ThresholdTest, NoLimitsMeansNoEvents)
{
    EXPECT_EQ(feed({}, {-1000, 0, 1000}), Events{});
}

// --- 讀設定 ---

TEST_P(ThresholdTest, AlarmNamesMatchTheDBusProperties)
{
    const std::vector<std::string> names{
        "Warning", "Critical", "PerformanceLoss", "SoftShutdown",
        "HardShutdown"};
    for (std::uint64_t severity = 0; severity < names.size(); ++severity)
    {
        EXPECT_EQ(feed({limit(severity, "greater than", 80)}, {80}),
                  (Events{{names[severity] + "AlarmHigh", true, 80}}));
        EXPECT_EQ(feed({limit(severity, "less than", 10)}, {10}),
                  (Events{{names[severity] + "AlarmLow", true, 10}}));
    }
}

TEST_P(ThresholdTest, NumbersMayComeAsAnyNumericType)
{
    // JSON 的 80 和 80.5 到了 D-Bus 上，型別會不一樣
    const Config integers{{"Severity", std::int64_t{1}},
                          {"Direction", "less than"},
                          {"Value", std::int64_t{-5}},
                          {"Hysteresis", std::uint64_t{2}}};
    EXPECT_EQ(feed({integers}, {-5, -3, -2.9}),
              (Events{{"CriticalAlarmLow", true, -5},
                      {"CriticalAlarmLow", false, -2.9}}));

    const Config reals{{"Severity", 1.0},
                       {"Direction", "less than"},
                       {"Value", std::uint64_t{5}}};
    EXPECT_EQ(feed({reals}, {5}), (Events{{"CriticalAlarmLow", true, 5}}));
}

TEST_P(ThresholdTest, RefusesAMissingField)
{
    for (const char* key : {"Severity", "Direction", "Value"})
    {
        Config config = high(80, 2);
        config.erase(key);
        EXPECT_EQ(create({config}), nullptr) << "少了 " << key;
    }
}

TEST_P(ThresholdTest, RefusesABadField)
{
    const std::vector<std::pair<std::string, subject::Value>> bad{
        {"Severity", std::uint64_t{5}},
        {"Severity", std::int64_t{-1}},
        {"Severity", 1.5},
        {"Severity", nan},
        {"Severity", "1"},
        {"Direction", "greater"},
        {"Direction", std::uint64_t{0}},
        {"Value", "80"},
        {"Value", nan},
        {"Value", infinity},
        {"Hysteresis", "2"},
        {"Hysteresis", -1.0},
        {"Hysteresis", nan},
        {"Hysteresis", infinity}};
    for (std::size_t i = 0; i < bad.size(); ++i)
    {
        Config config = high(80, 2);
        config[bad[i].first] = bad[i].second;
        EXPECT_EQ(create({config}), nullptr)
            << "第 " << i << " 個：" << bad[i].first;
    }
}

TEST_P(ThresholdTest, IgnoresUnknownFields)
{
    Config config = high(80);
    config["Name"] = "upper warning";
    EXPECT_EQ(feed({config}, {80}).size(), 1U);
}

TEST_P(ThresholdTest, OneBadLimitRefusesAll)
{
    // 前兩個是好的，第三個才壞：已經配置的東西要還回去，靠 ASan 檢查
    EXPECT_EQ(create({high(80), low(10), Config{}}), nullptr);
}

TEST_P(ThresholdTest, RefusesTwoLimitsForTheSameAlarm)
{
    // 80 和 90 都叫 WarningAlarmHigh，讀到 85 時一個說有、一個說沒有
    EXPECT_EQ(create({high(80), high(90)}), nullptr);
    EXPECT_NE(create({high(80), low(80)}), nullptr);
}

// --- 兩個版本互相對照 ---

TEST(ThresholdComparison, EveryVersionGivesTheSameEvents)
{
    const std::vector<Config> configs{
        limit(0, "greater than", 80, 2), limit(1, "greater than", 90, 1.5),
        limit(0, "less than", 10), limit(1, "less than", 0, 3)};

    // 種子固定，每次都是同一串讀值。走一步、偶爾讀不到，像真的感測器
    std::mt19937 random(2);
    std::normal_distribution<double> step(0, 4);
    std::vector<double> readings;
    double reading = 45;
    for (int i = 0; i < 100000; ++i)
    {
        reading = std::clamp(reading + step(random), -20.0, 110.0);
        readings.push_back(random() % 50 == 0 ? nan : reading);
    }

    std::vector<Events> results;
    for (const auto& version : subject::versions())
    {
        auto monitor = version.create(configs, true);
        ASSERT_NE(monitor, nullptr) << version.name;
        for (double value : readings)
        {
            monitor->update(value);
        }
        results.push_back(monitor->events);
    }

    ASSERT_FALSE(results.empty());
    EXPECT_GT(results.front().size(), 1000U); // 沒有事件的話，相等不代表什麼
    for (const auto& events : results)
    {
        EXPECT_EQ(events, results.front());
    }
    RecordProperty("events", static_cast<int>(results.front().size()));
}

INSTANTIATE_TEST_SUITE_P(Both, ThresholdTest,
                         testing::ValuesIn(subject::versions()),
                         [](const auto& info) { return info.param.name; });

} // namespace
