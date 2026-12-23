#pragma once

// 把一段文字存進檔案，而且斷電時不會留下半個檔案。

#include <filesystem>
#include <optional>
#include <string>
#include <string_view>

namespace bootcounter
{

class StateFile
{
  public:
    explicit StateFile(std::filesystem::path path);

    // 檔案不存在回傳 nullopt。存在但讀不到（沒有權限、磁碟錯誤）丟出
    // std::system_error。這兩件事要分開：不存在可以從頭開始數，
    // 讀不到的話，好的次數可能還在裡面，不能蓋掉它。
    std::optional<std::string> read() const;

    // 換成新的內容。失敗時丟出 std::system_error，舊的內容還在。
    // 例外是最後一步，fsync 目錄失敗：檔案已經是新的，但斷電後可能變回舊的。
    void write(std::string_view text) const;

    // 把內容損壞的檔案改名成 *.corrupt 留下來，回傳新的路徑
    std::filesystem::path moveAside() const;

    const std::filesystem::path& path() const
    {
        return file;
    }

  private:
    std::filesystem::path file;
};

} // namespace bootcounter
