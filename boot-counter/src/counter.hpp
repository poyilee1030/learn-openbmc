#pragma once

// 開機計數器。把規則（state）和檔案（state_file）接起來，還是不認得 D-Bus。

#include "state.hpp"
#include "state_file.hpp"

#include <cstdint>
#include <string>

namespace bootcounter
{

class Counter
{
  public:
    // 讀檔案、需要的話加一、存回去。檔案有狀況時：
    //   不存在    從 1 開始
    //   內容損壞  改名留下來，從 1 開始
    //   無法寫入  次數照算，只是沒有存成。在 stderr 說一聲，繼續服務
    //   讀不到    丟出 std::system_error，不知道次數就不要亂說
    Counter(StateFile stateFile, const std::string& bootId);

    std::uint64_t count() const
    {
        return state.count;
    }

    // 歸零並存檔，回傳歸零前的次數。
    // 存不進去就丟出 std::system_error，次數不變。
    std::uint64_t reset();

  private:
    StateFile file;
    State state;
};

} // namespace bootcounter
