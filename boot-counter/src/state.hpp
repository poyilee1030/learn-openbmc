#pragma once

// 計數的規則，和存進檔案的格式。這一層不碰檔案，也不碰 D-Bus，
// 所以每一種情況都能在單元測試裡直接餵進來。

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>

namespace bootcounter
{

struct State
{
    std::uint64_t count = 0;

    // 最後一次加一是在哪一次開機。kernel 每次開機會產生一個新的編號，
    // 放在 /proc/sys/kernel/random/boot_id
    std::string bootId;

    bool operator==(const State&) const = default;
};

// 服務啟動時，次數應該變成多少。saved 是檔案裡的內容，nullopt 是還沒存過。
// 只有開機編號換了才加一，所以服務當掉再被重新啟動，次數不會變。
State onStart(const std::optional<State>& saved, const std::string& bootId);

// 檔案只有一行：「次數 開機編號」，用換行結尾
std::string toText(const State& state);

// 格式有一點不對就回傳 nullopt，不猜。結尾的換行也一定要有，
// 少了它代表檔案被截斷，前面的內容不能信。
std::optional<State> fromText(std::string_view text);

} // namespace bootcounter
