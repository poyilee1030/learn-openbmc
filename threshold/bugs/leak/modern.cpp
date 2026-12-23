// 預期：正常結束 | 沒有東西要記得
// 同一個位置提早離開。unique_ptr 離開時自己會 delete，沒有「忘記」這回事。

#include <cstdio>
#include <memory>

struct Monitor
{
    double thresholds[4];
};

std::unique_ptr<Monitor> makeMonitor(bool configIsGood)
{
    auto monitor = std::make_unique<Monitor>();
    if (!configIsGood)
    {
        return nullptr;
    }
    return monitor;
}

int main()
{
    if (!makeMonitor(false))
    {
        std::puts("沒有東西要記得");
    }
}
