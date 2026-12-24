#include "event_loop.hpp"

#include <chrono>
#include <functional>

#include <gtest/gtest.h>

namespace
{

using namespace std::chrono_literals;

// counter_test.cpp 用的是假的 FakeLoop。這裡用真的 timer，確定真的也是這樣

TEST(EventLoopTest, TaskCanAskForAnotherOne)
{
    // 計數器再試一次還是存不進去時，就是在這裡面約下一次
    bootcounter::EventLoop loop;
    int times = 0;
    std::function<void()> task = [&] {
        if (++times < 3)
        {
            loop.later(1ms, task);
        }
    };
    loop.later(1ms, task);
    // 約的那一次如果不見了，會等到這個才醒來，不會一直卡著
    bool tooLate = false;
    sdbusplus::Timer limit(loop.get(), [&] { tooLate = true; });
    limit.start(5s);
    while (times < 3 && !tooLate)
    {
        loop.once();
    }
    EXPECT_EQ(times, 3);
}

TEST(EventLoopTest, NewTaskReplacesTheOldOne)
{
    bootcounter::EventLoop loop;
    int first = 0;
    int second = 0;
    loop.later(1ms, [&] { ++first; });
    loop.later(2ms, [&] { ++second; });
    while (second == 0)
    {
        loop.once();
    }
    EXPECT_EQ(first, 0);
}

} // namespace
