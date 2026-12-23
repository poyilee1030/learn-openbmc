#include "counter.hpp"

#include <filesystem>
#include <iostream>
#include <optional>
#include <system_error>
#include <utility>

namespace bootcounter
{

Counter::Counter(StateFile stateFile, const std::string& bootId) :
    file(std::move(stateFile))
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
        std::cerr << "次數沒有存成，下次開機會少算：" << error.what() << '\n';
    }
}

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
