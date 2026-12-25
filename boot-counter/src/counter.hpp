#pragma once

// 開機計數器。把規則（state）和檔案（state_file）接起來，還是不認得 D-Bus。

#include "state.hpp"
#include "state_file.hpp"

#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>

namespace bootcounter
{

// 「過這麼久之後，做這件事」。真的在等的是事件迴圈，在 main.cpp。
// 測試給的是假的，不用真的等。同一時間只會有一件事在等
using Later = std::function<void(std::chrono::seconds, std::function<void()>)>;

class Counter
{
  public:
    // 讀檔案、需要的話加一、存回去。檔案有狀況時：
    //   不存在    從 1 開始
    //   內容損壞  改名留下來，從 1 開始。改不了名，就不存檔，免得蓋掉它
    //   無法寫入  次數照算，在 stderr 說一聲，繼續服務，過一陣子再存
    //   讀不到    丟出 std::system_error，不知道次數就不要亂說
    Counter(StateFile stateFile, const std::string& bootId, Later later);
    ~Counter();

    // 等著再存的那件事記得這個物件在哪裡，所以不能複製，也不能搬走
    Counter(const Counter&) = delete;
    Counter& operator=(const Counter&) = delete;

    std::uint64_t count() const
    {
        return state.count;
    }

    // 歸零並存檔，回傳歸零前的次數。
    // 存不進去就丟出 std::system_error，次數不變。
    std::uint64_t reset();

  private:
    class Retry;

    void save(const State& next);

    StateFile file;
    State state;
    bool damaged = false;         // 看不懂的舊檔案還在原來的位置
    Later later;
    std::shared_ptr<Retry> retry; // 次數還沒存成時才有
};

} // namespace bootcounter
