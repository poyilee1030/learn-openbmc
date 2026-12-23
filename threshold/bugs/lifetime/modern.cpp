// 預期：執行時被 ASan 抓到 | heap-use-after-free
// 現代版照樣寫得出來的 bug：lambda 抓了 this，執行時物件已經不在。
// 編譯沒有警告，要跑到那一行、而且開著 ASan 才會被抓到。

#include <cstdio>
#include <functional>
#include <memory>
#include <string>
#include <vector>

// 代替 event loop：現在先記下來，等一下才執行
std::vector<std::function<void()>> later;

class Sensor
{
  public:
    void startReading()
    {
        later.push_back([this] { std::printf("%s 讀完了\n", name.c_str()); });
    }

  private:
    std::string name = "CPU Temp";
};

int main()
{
    auto sensor = std::make_unique<Sensor>();
    sensor->startReading();
    sensor.reset(); // 設定改了，感測器被移除

    for (const auto& task : later)
    {
        task(); // 這時才輪到剛剛那個 lambda
    }
}
