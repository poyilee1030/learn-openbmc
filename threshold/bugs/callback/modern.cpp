// 預期：正常結束 | 風扇轉速設成 80
// lambda 自己帶著 speed，型別是什麼編譯器一路都知道，沒有地方可以轉錯。

#include <cstdio>
#include <functional>

void notify(const std::function<void()>& callback)
{
    callback();
}

int main()
{
    const double speed = 80;
    notify([speed] { std::printf("風扇轉速設成 %.0f\n", speed); });
}
