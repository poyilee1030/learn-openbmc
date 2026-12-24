#pragma once

#include <systemd/sd-event.h>

#include <sdbusplus/timer.hpp>

#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <system_error>
#include <utility>

namespace bootcounter
{

// 事件迴圈：D-Bus 有訊息來，或約好的時間到了，就叫起對應的函式。其他時間都在睡
class EventLoop
{
  public:
    // 這裡抓 this 沒有問題：timer 是成員，和這個物件一起消失，之後不會再叫了
    EventLoop() : event(create()), timer(event.get(), [this] { due = true; }) {}

    // timer 記得這個物件在哪裡，所以不能複製，也不能搬走
    EventLoop(const EventLoop&) = delete;
    EventLoop& operator=(const EventLoop&) = delete;

    // 過 wait 這麼久之後執行 todo。只記得一件，再約一次就換成新的
    void later(std::chrono::microseconds wait, std::function<void()> todo)
    {
        task = std::move(todo);
        due = false;
        timer.start(wait);
    }

    // 等到有事情，做完一件就回來
    void once()
    {
        const int result = sd_event_run(event.get(), UINT64_MAX);
        if (result < 0)
        {
            throw std::system_error(-result, std::generic_category(),
                                    "sd_event_run");
        }
        // 約好的事在這裡做，不在 timer 的 callback 裡做：callback 回去之後，
        // sdbusplus 會把 timer 停掉，在裡面再約的那一次就跟著不見
        if (std::exchange(due, false))
        {
            // 先拿出來再執行，因為它可能會再約下一次，那會換掉 task
            std::exchange(task, nullptr)();
        }
    }

    sd_event* get() const
    {
        return event.get();
    }

  private:
    struct Release
    {
        void operator()(sd_event* loop) const
        {
            sd_event_unref(loop);
        }
    };
    using Event = std::unique_ptr<sd_event, Release>;

    static Event create()
    {
        sd_event* loop = nullptr;
        const int result = sd_event_new(&loop);
        if (result < 0)
        {
            throw std::system_error(-result, std::generic_category(),
                                    "sd_event_new");
        }
        return Event(loop);
    }

    Event event;
    std::function<void()> task;
    bool due = false; // 時間到了，還沒做
    sdbusplus::Timer timer;
};

} // namespace bootcounter
