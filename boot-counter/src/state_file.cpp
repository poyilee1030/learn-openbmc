#include "state_file.hpp"

#include <fcntl.h>
#include <unistd.h>

#include <array>
#include <cerrno>
#include <iostream>
#include <system_error>
#include <utility>

namespace bootcounter
{

namespace
{

// errno 是 C 函式放失敗原因的地方，下一個呼叫就可能改掉它，所以馬上包成例外
[[noreturn]] void fail(const std::string& what)
{
    throw std::system_error(errno, std::generic_category(), what);
}

// open() 給的是一個整數（file descriptor），用完要 close()。
// 把它放進物件，丟例外離開時也會關掉，和 Step 2 的 unique_ptr 同一個道理
class Descriptor
{
  public:
    Descriptor(const std::filesystem::path& path, int flags) :
        // 0644：自己可以讀寫，別人只能讀。只有建立新檔案時才用得到
        fd(open(path.c_str(), flags | O_CLOEXEC, 0644))
    {}

    ~Descriptor()
    {
        if (fd >= 0)
        {
            close(fd);
        }
    }

    Descriptor(const Descriptor&) = delete;
    Descriptor& operator=(const Descriptor&) = delete;

    bool isOpen() const
    {
        return fd >= 0;
    }

    int get() const
    {
        return fd;
    }

  private:
    int fd;
};

void writeAll(const Descriptor& out, std::string_view text,
              const std::string& name)
{
    // write() 可以只寫一部分就回來，回傳值是這次寫了幾個 byte
    while (!text.empty())
    {
        const ssize_t written = ::write(out.get(), text.data(), text.size());
        if (written < 0)
        {
            fail("寫入 " + name);
        }
        text.remove_prefix(static_cast<std::size_t>(written));
    }
}

} // namespace

StateFile::StateFile(std::filesystem::path path) : file(std::move(path)) {}

std::optional<std::string> StateFile::read() const
{
    const Descriptor in(file, O_RDONLY);
    if (!in.isOpen())
    {
        if (errno == ENOENT)
        {
            return std::nullopt;
        }
        fail("開啟 " + file.string());
    }

    std::string text;
    std::array<char, 4096> buffer{};
    while (true)
    {
        const ssize_t size = ::read(in.get(), buffer.data(), buffer.size());
        if (size < 0)
        {
            fail("讀取 " + file.string());
        }
        if (size == 0) // 讀到結尾
        {
            return text;
        }
        text.append(buffer.data(), static_cast<std::size_t>(size));
    }
}

void StateFile::write(std::string_view text) const
{
    // 暫存檔要在同一個目錄，因為 rename() 不能跨檔案系統。
    // 名稱是固定的，斷電留下來的那個，下次就會被蓋掉，不會越積越多
    const std::string temporary = file.string() + ".tmp";

    // 最後要 fsync 目錄，先打開它。打不開的話，現在失敗什麼都還沒動
    const std::filesystem::path parent =
        file.has_parent_path() ? file.parent_path() : ".";
    const Descriptor directory(parent, O_RDONLY | O_DIRECTORY);
    if (!directory.isOpen())
    {
        fail("開啟 " + parent.string());
    }

    try
    {
        const Descriptor out(temporary, O_WRONLY | O_CREAT | O_TRUNC);
        if (!out.isOpen())
        {
            fail("建立 " + temporary);
        }
        writeAll(out, text, temporary);
        // write() 只把資料交給 kernel。fsync() 等到真的寫進磁碟才回來。
        // 少了它，斷電後可能名字換好了，內容卻還是空的
        if (fsync(out.get()) != 0)
        {
            fail("fsync " + temporary);
        }
        // rename() 一步換好：別人看到的不是舊的整份，就是新的整份
        if (rename(temporary.c_str(), file.c_str()) != 0)
        {
            fail("改名成 " + file.string());
        }
    }
    catch (const std::system_error&)
    {
        unlink(temporary.c_str());
        throw;
    }

    // 「這個名字指到哪個檔案」記在目錄裡，目錄也要 fsync，
    // 不然斷電後可能又變回舊的那一份。
    // 這裡失敗不能丟例外：名字已經換了，說「沒存成」就和檔案對不起來
    if (fsync(directory.get()) != 0)
    {
        const std::string reason = std::generic_category().message(errno);
        std::cerr << file.string() << " 已經是新的，但斷電後可能變回舊的："
                  << reason << '\n';
    }
}

std::filesystem::path StateFile::moveAside() const
{
    const std::filesystem::path kept = file.string() + ".corrupt";
    if (rename(file.c_str(), kept.c_str()) != 0)
    {
        fail("改名成 " + kept.string());
    }
    return kept;
}

} // namespace bootcounter
