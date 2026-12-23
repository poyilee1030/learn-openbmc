// 預期：編譯失敗 | use of deleted function
// 用真的 Monitor 犯同樣的錯。就算沒有寫 = delete，成員是 std::vector，
// 複製時會有自己的一份，也不會 delete 兩次。

#include "modern/threshold.hpp"

int main()
{
    const auto first = threshold::modern::makeMonitor({}, {});
    threshold::modern::Monitor second = *first;
}
