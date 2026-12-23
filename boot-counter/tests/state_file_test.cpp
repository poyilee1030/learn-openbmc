#include "state_file.hpp"
#include "temp_dir.hpp"

#include <signal.h>
#include <sys/resource.h>

#include <filesystem>
#include <iterator>
#include <optional>
#include <string>
#include <system_error>

#include <gtest/gtest.h>

using bootcounter::StateFile;

namespace
{

// 這段期間，任何檔案都不能超過 bytes。寫到一半失敗，和磁碟滿了一樣
class FileSizeLimit
{
  public:
    explicit FileSizeLimit(rlim_t bytes)
    {
        getrlimit(RLIMIT_FSIZE, &before);
        rlimit now = before;
        now.rlim_cur = bytes;
        setrlimit(RLIMIT_FSIZE, &now);
        // 預設會收到 SIGXFSZ 直接結束，忽略它，write() 才會回傳錯誤
        handler = signal(SIGXFSZ, SIG_IGN);
    }

    ~FileSizeLimit()
    {
        setrlimit(RLIMIT_FSIZE, &before);
        signal(SIGXFSZ, handler);
    }

    FileSizeLimit(const FileSizeLimit&) = delete;
    FileSizeLimit& operator=(const FileSizeLimit&) = delete;

  private:
    rlimit before = {};
    sighandler_t handler = nullptr;
};

TEST(StateFileRead, MissingFileIsNotAnError)
{
    const TempDir dir;
    EXPECT_EQ(StateFile(dir / "count").read(), std::nullopt);
    EXPECT_EQ(StateFile(dir / "no-such-dir/count").read(), std::nullopt);
}

TEST(StateFileRead, EmptyFileIsNotAMissingFile)
{
    const TempDir dir;
    spill(dir / "count", "");
    EXPECT_EQ(StateFile(dir / "count").read(), "");
}

TEST(StateFileRead, ReturnsEveryByte)
{
    const TempDir dir;
    const std::string text = std::string("a\0b\n", 4) + std::string(9000, 'x');
    spill(dir / "count", text);
    EXPECT_EQ(StateFile(dir / "count").read(), text);
}

TEST(StateFileRead, UnreadableFileIsNotAMissingFile)
{
    const TempDir dir;
    // 用 root 跑測試時，拿掉權限也讀得到，所以用目錄代替讀不到的檔案
    std::filesystem::create_directory(dir / "count");
    EXPECT_THROW(StateFile(dir / "count").read(), std::system_error);

    // 上面是打開了卻讀不到，這裡是連打開都不行
    spill(dir / "file", "");
    EXPECT_THROW(StateFile(dir / "file/count").read(), std::system_error);
}

TEST(StateFileWrite, CreatesTheFileAndLeavesNothingElse)
{
    const TempDir dir;
    StateFile(dir / "count").write("7 boot-a\n");
    EXPECT_EQ(slurp(dir / "count"), "7 boot-a\n");
    EXPECT_EQ(dir.size(), 1);
}

TEST(StateFileWrite, SwapsInANewFileInsteadOfEditingTheOldOne)
{
    const TempDir dir;
    spill(dir / "count", "a much longer line than the new one\n");
    const auto before = inodeOf(dir / "count");
    StateFile(dir / "count").write("8 boot-b\n");
    EXPECT_EQ(slurp(dir / "count"), "8 boot-b\n");
    EXPECT_NE(inodeOf(dir / "count"), before);
}

TEST(StateFileWrite, FailureHalfwayKeepsTheOldContent)
{
    const TempDir dir;
    spill(dir / "count", "7 boot-a\n");
    {
        const FileSizeLimit limit(4);
        EXPECT_THROW(StateFile(dir / "count").write("8 boot-b\n"),
                     std::system_error);
    }
    EXPECT_EQ(slurp(dir / "count"), "7 boot-a\n");
    EXPECT_EQ(dir.size(), 1) << "寫到一半的暫存檔要刪掉";
}

TEST(StateFileWrite, IgnoresWhatAPowerCutLeftBehind)
{
    const TempDir dir;
    spill(dir / "count", "7 boot-a\n");
    spill(dir / "count.tmp", "half of an older and longer line");
    EXPECT_EQ(StateFile(dir / "count").read(), "7 boot-a\n");
    StateFile(dir / "count").write("8 boot-b\n");
    EXPECT_EQ(slurp(dir / "count"), "8 boot-b\n");
    EXPECT_EQ(dir.size(), 1);
}

TEST(StateFileWrite, FailureToRenameLeavesNothingBehind)
{
    const TempDir dir;
    std::filesystem::create_directory(dir / "count");
    EXPECT_THROW(StateFile(dir / "count").write("1 boot-a\n"),
                 std::system_error);
    EXPECT_EQ(dir.size(), 1);
}

TEST(StateFileWrite, SaysWhyItFailed)
{
    const auto reason = [](const std::filesystem::path& path) {
        try
        {
            StateFile(path).write("1 boot-a\n");
        }
        catch (const std::system_error& error)
        {
            return error.code();
        }
        return std::error_code{}; // 沒有失敗
    };
    const TempDir dir;
    EXPECT_EQ(reason(dir / "no-such-dir/count"),
              std::errc::no_such_file_or_directory);
    std::filesystem::create_directory(dir / "count.tmp");
    EXPECT_EQ(reason(dir / "count"), std::errc::is_a_directory);
}

TEST(StateFile, ClosesEveryFileItOpens)
{
    const auto openFiles = [] {
        return std::distance(
            std::filesystem::directory_iterator("/proc/self/fd"), {});
    };
    const TempDir dir;
    const auto before = openFiles();
    StateFile(dir / "count").write("1 boot-a\n");
    StateFile(dir / "count").read();
    std::filesystem::create_directory(dir / "directory");
    EXPECT_THROW(StateFile(dir / "directory").read(), std::system_error);
    EXPECT_EQ(openFiles(), before);
}

TEST(StateFileMoveAside, KeepsTheContentUnderAnotherName)
{
    const TempDir dir;
    spill(dir / "count", "garbage");
    spill(dir / "count.corrupt", "older garbage");
    EXPECT_EQ(StateFile(dir / "count").moveAside(), dir / "count.corrupt");
    EXPECT_EQ(slurp(dir / "count.corrupt"), "garbage");
    EXPECT_EQ(dir.size(), 1);
}

} // namespace
