// 預期：正常結束 | 感測器已經不在，不做事
// dbus-sensors 的寫法：lambda 抓 weak_ptr，執行時先用 lock() 問物件還在不在。

#include <cstdio>
#include <functional>
#include <memory>
#include <string>
#include <vector>

std::vector<std::function<void()>> later;

// 繼承這個之後，物件可以拿到指向自己的 weak_ptr。前提是它由 shared_ptr 管理
class Sensor : public std::enable_shared_from_this<Sensor>
{
  public:
    void startReading()
    {
        later.push_back([weak = weak_from_this()] {
            const auto self = weak.lock(); // 還在的話，這段期間不會被刪掉
            if (!self)
            {
                std::puts("感測器已經不在，不做事");
                return;
            }
            std::printf("%s 讀完了\n", self->name.c_str());
        });
    }

  private:
    std::string name = "CPU Temp";
};

int main()
{
    auto sensor = std::make_shared<Sensor>();
    sensor->startReading();
    sensor.reset();

    for (const auto& task : later)
    {
        task();
    }
}
