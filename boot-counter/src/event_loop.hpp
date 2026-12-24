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
    //
    // 約好的事在 callback 裡就做，不留到迴圈裡。它丟出沒有人接的例外時，
    // 在 BMC 上會當場結束，留下 core；留到迴圈裡的話，例外會傳到 main()，
    // 只印一行字就結束，看不出是哪裡丟的（Step 16 實測）
    EventLoop() :
        event(create()), timer(event.get(), [this] {
            timer.stop(); // 只要一次
            // 先拿出來再執行，因為它可能會再約下一次，那會換掉 task
            std::exchange(task, nullptr)();
        })
    {}

    // timer 記得這個物件在哪裡，所以不能複製，也不能搬走
    EventLoop(const EventLoop&) = delete;
    EventLoop& operator=(const EventLoop&) = delete;

    // 過 wait 這麼久之後執行 todo。只記得一件，再約一次就換成新的
    void later(std::chrono::microseconds wait, std::function<void()> todo)
    {
        task = std::move(todo);
        // true 是「每隔這麼久一次」，到了再自己停掉。用預設的「只有一次」的話，
        // sdbusplus 執行完 callback 會把 timer 停掉，在裡面再約的那一次就不見了
        timer.start(wait, true);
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
    sdbusplus::Timer timer;
};

} // namespace bootcounter
