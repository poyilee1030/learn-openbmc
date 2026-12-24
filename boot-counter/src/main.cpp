// 開機計數器的 D-Bus 服務。
//
//   boot-counter 次數檔 [開機編號檔]
//
// 開機編號檔預設是 /proc/sys/kernel/random/boot_id。換成別的檔案，
// 就能在電腦上假裝重開機。
// 結束碼：1 = 讀不到檔案，或連不上 D-Bus；2 = 用法不對。正常時不會自己結束

#include "counter.hpp"

#include <systemd/sd-event.h>

#include <io/github/poyilee1030/BootCounter/error.hpp>
#include <io/github/poyilee1030/BootCounter/server.hpp>
#include <sdbusplus/bus.hpp>
#include <sdbusplus/server.hpp>
#include <sdbusplus/timer.hpp>

#include <chrono>
#include <cstdint>
#include <exception>
#include <fstream>
#include <functional>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <system_error>
#include <utility>

namespace
{

// sdbus++ 從 YAML 產生的 class。它認得 D-Bus，但 reset() 是純虛擬函式，
// 要由我們來寫。object_t 再幫它加上「物件出現、消失」的通知
using Generated = sdbusplus::server::object_t<
    sdbusplus::server::io::github::poyilee1030::BootCounter>;

class Service : public Generated
{
  public:
    Service(sdbusplus::bus_t& bus, bootcounter::Counter& bootCounter) :
        // defer_emit：先不要通知大家物件出現了，等 Count 填好再說
        Generated(bus, instance_path, action::defer_emit), counter(bootCounter)
    {
        // true 是不要發 PropertiesChanged，因為還沒有人看過舊的值
        count(counter.count(), true);
        emit_object_added();
    }

    // 有人呼叫 Reset 時，產生的程式碼會轉到這裡
    void reset() override
    {
        std::uint64_t previous = 0;
        try
        {
            previous = counter.reset();
        }
        catch (const std::exception& error)
        {
            // 只有 YAML 列出的錯誤會變成 D-Bus 的錯誤回給對方。
            // 別的例外會一路傳到 EventLoop::run()，整個服務就結束了
            using sdbusplus::error::io::github::poyilee1030::boot_counter::
                SaveFailed;
            std::cerr << "Reset 沒有存成：" << error.what() << '\n';
            throw SaveFailed();
        }
        count(0); // 值有變的話，會自動發出 PropertiesChanged
        cleared(previous); // 我們自己定義的 signal
    }

  private:
    bootcounter::Counter& counter;
};

// 事件迴圈：D-Bus 有訊息來，或約好的時間到了，就叫起對應的函式。其他時間都在睡
class EventLoop
{
  public:
    // 這裡抓 this 沒有問題：timer 是成員，和這個物件一起消失，之後不會再叫了
    EventLoop() :
        event(create()), timer(event.get(), [this] {
            // 先拿出來再執行，因為它可能會再約下一次，那會換掉 task
            std::exchange(task, nullptr)();
        })
    {}

    // 過 wait 這麼久之後執行 todo。只記得一件，再約一次就換成新的
    void later(std::chrono::seconds wait, std::function<void()> todo)
    {
        task = std::move(todo);
        timer.start(wait);
    }

    [[noreturn]] void run(sdbusplus::bus_t& bus)
    {
        bus.attach_event(event.get(), SD_EVENT_PRIORITY_NORMAL);
        while (true)
        {
            // 等到有事情，做完一件就回來
            const int result = sd_event_run(event.get(), UINT64_MAX);
            if (result < 0)
            {
                throw std::system_error(-result, std::generic_category(),
                                        "sd_event_run");
            }
            // sdbusplus 把 method 丟出的例外先留著，叫這個才會丟出來。
            // 和 D-Bus 斷線了，也是它會說
            bus.process_discard();
        }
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

std::string readBootId(const char* path)
{
    std::ifstream in(path);
    std::string id;
    if (!(in >> id))
    {
        throw std::runtime_error(std::string("讀不到開機編號：") + path);
    }
    return id;
}

} // namespace

int main(int argc, char* argv[])
{
    if (argc != 2 && argc != 3)
    {
        std::cerr << "用法: boot-counter 次數檔 [開機編號檔]\n";
        return 2;
    }

    try
    {
        EventLoop loop;
        bootcounter::Counter counter(
            bootcounter::StateFile(argv[1]),
            readBootId(argc == 3 ? argv[2] : "/proc/sys/kernel/random/boot_id"),
            [&loop](std::chrono::seconds wait, std::function<void()> todo) {
                loop.later(wait, std::move(todo));
            });

        // 連到哪一條 bus 看環境：登入的使用者是 session bus，
        // 系統服務是 system bus。DBUS_STARTER_BUS_TYPE 可以指定
        auto bus = sdbusplus::bus::new_default();
        // 有了它，用 ObjectManager 的人才收得到物件出現的通知
        sdbusplus::server::manager_t manager(bus, Service::instance_path);
        Service service(bus, counter);

        // 名稱最後才登記。別人看到這個名稱時，物件和次數都已經準備好了
        bus.request_name(Service::default_service);
        loop.run(bus);
    }
    catch (const std::exception& error)
    {
        std::cerr << "boot-counter: " << error.what() << '\n';
        return 1;
    }
}
