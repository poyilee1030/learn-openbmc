// 預期：沒有人發現 | 風扇轉速設成 0
// 註冊時給的是 double，callback 卻把 void* 轉成 int*。編譯器看不出來。

#include <cstdio>

typedef void (*Callback)(void* context);

void notify(Callback callback, void* context)
{
    callback(context);
}

void setFan(void* context)
{
    std::printf("風扇轉速設成 %d\n", *static_cast<int*>(context));
}

int main()
{
    double speed = 80;
    notify(setFan, &speed);
}
