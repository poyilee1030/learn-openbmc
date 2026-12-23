// 預期：執行時被 ASan 抓到 | detected memory leaks
// 函式中途離開，忘了把已經 new 的東西還回去。

struct Monitor
{
    double thresholds[4];
};

Monitor* createMonitor(bool configIsGood)
{
    Monitor* monitor = new Monitor;
    if (!configIsGood)
    {
        return nullptr; // 少了 delete monitor
    }
    return monitor;
}

int main()
{
    delete createMonitor(false);
}
