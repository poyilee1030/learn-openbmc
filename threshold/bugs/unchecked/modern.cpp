// 預期：編譯失敗 | std::optional<threshold::modern::Threshold>
// 用真的 parseThreshold 犯同樣的錯。optional<Threshold> 不是 Threshold，
// 沒有先處理「沒有值」的情況，就拿不到裡面的東西。

#include "modern/threshold.hpp"

using namespace threshold::modern;

int main()
{
    const Config config{{"Severity", std::uint64_t{1}}};
    return nextState(parseThreshold(config), false, 25);
}
