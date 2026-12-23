// 預期：執行時被 ASan 抓到 | attempting double-free
// 少寫「禁止複製」那兩行，編譯器會自動產生逐一抄成員的版本，指標也照抄。

struct Monitor
{
    explicit Monitor(int count) : alarms(new bool[count]) {}
    ~Monitor()
    {
        delete[] alarms;
    }
    bool* alarms;
};

int main()
{
    Monitor first(4);
    Monitor second = first; // 兩個物件指到同一塊記憶體
} // 離開時各 delete 一次
