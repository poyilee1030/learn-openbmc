#include "counter.hpp"

#include <algorithm>
#include <chrono>
#include <filesystem>
#include <iostream>
#include <memory>
#include <optional>
#include <system_error>
#include <utility>

namespace bootcounter
{

// 次數沒有存成時，過一陣子再試，直到存成為止。
// Counter 不需要它了就會丟掉它，那時可能還有一次在等
class Counter::Retry : public std::enable_shared_from_this<Retry>
{
  public:
    explicit Retry(Counter& owner) : counter(owner) {}

    void schedule()
    {
        // 輪到它的時候，這個物件可能已經不在了，所以不能抓 this。
        // weak_ptr 不會留住物件，但問得到它還在不在。還在的話，
        // lock() 給的 self 會留住它，做完 run() 才放手
        counter.later(wait, [weak = weak_from_this()] {
            if (const auto self = weak.lock())
            {
                self->run();
            }
        });
    }

  private:
    void run()
    {
        try
        {
            counter.save(counter.state);
        }
        catch (const std::system_error&)
        {
            // 不再寫進 log：flash 滿的時候，log 也在同一個地方
            wait = std::min<std::chrono::seconds>(wait * 2, longest);
            schedule();
        }
    }

    static constexpr std::chrono::minutes longest{10};

    Counter& counter;
    std::chrono::seconds wait{10};
};

Counter::Counter(StateFile stateFile, const std::string& bootId,
                 Later eventLoop) :
    file(std::move(stateFile)), later(std::move(eventLoop))
{
    // 讀不到時 read() 會丟例外，這裡不接，讓整個服務停下來
    const std::optional<std::string> text = file.read();
    const std::optional<State> saved = text ? fromText(*text) : std::nullopt;
    damaged = text && !saved;
    state = onStart(saved, bootId);
    if (saved == state)
    {
        return; // 同一次開機重新啟動，沒有東西要存
    }

    // stderr 在 BMC 上會進 journal，用 journalctl 看得到
    try
    {
        if (damaged)
        {
            std::cerr << file.path().string() << " 的內容看不懂，從 1 開始數\n";
        }
        save(state);
    }
    catch (const std::system_error& error)
    {
        std::cerr << "次數沒有存成，過一陣子再試：" << error.what() << '\n';
        retry = std::make_shared<Retry>(*this);
        retry->schedule();
    }
}

Counter::~Counter() = default; // 在標頭檔裡，還不知道 Retry 長什麼樣子

void Counter::save(const State& next)
{
    if (damaged)
    {
        // 改名失敗會丟例外，後面的 write() 就不會執行，不會蓋掉它
        const std::filesystem::path kept = file.moveAside();
        damaged = false;
        std::cerr << "原來的檔案留在 " << kept.string() << '\n';
    }
    file.write(toText(next));
    if (retry)
    {
        std::cerr << file.path().string() << " 存成了，不用再試\n";
        retry.reset();
    }
}

std::uint64_t Counter::reset()
{
    State cleared = state;
    cleared.count = 0;
    // 先存檔，成功了才改記憶體裡的。反過來的話，存檔失敗時
    // D-Bus 上說 0，重開機後舊的次數又跑回來
    save(cleared);
    return std::exchange(state, cleared).count;
}

} // namespace bootcounter
