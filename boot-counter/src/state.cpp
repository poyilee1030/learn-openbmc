#include "state.hpp"

#include <algorithm>
#include <charconv>
#include <limits>
#include <system_error>

namespace bootcounter
{

State onStart(const std::optional<State>& saved, const std::string& bootId)
{
    State state = saved.value_or(State{});
    if (state.bootId == bootId)
    {
        return state;
    }
    // 無號整數加過頭會變回 0，看起來像剛歸零，所以停在最大值
    if (state.count != std::numeric_limits<std::uint64_t>::max())
    {
        ++state.count;
    }
    state.bootId = bootId;
    return state;
}

std::string toText(const State& state)
{
    return std::to_string(state.count) + " " + state.bootId + "\n";
}

std::optional<State> fromText(std::string_view text)
{
    State state;
    const char* const end = text.data() + text.size();

    // from_chars 不收正負號、空白和 0x，超過範圍會回報，
    // 不像 atoi 默默給錯的數字。next 是第一個沒讀進去的字元
    const auto [next, error] = std::from_chars(text.data(), end, state.count);
    if (error != std::errc{} || next == end || *next != ' ')
    {
        return std::nullopt;
    }

    // 剩下的要剛好是「開機編號加一個換行」。編號裡只能有看得見的字元，
    // 所以多出來的空白、第二行和斷電留下的 0 都會被擋下來
    std::string_view rest(next + 1, end);
    if (rest.size() < 2 || rest.back() != '\n')
    {
        return std::nullopt;
    }
    rest.remove_suffix(1);
    if (!std::ranges::all_of(rest, [](char c) { return c > ' ' && c <= '~'; }))
    {
        return std::nullopt;
    }
    state.bootId = rest;
    return state;
}

} // namespace bootcounter
