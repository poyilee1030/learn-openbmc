#include "counter.hpp"
#include "temp_dir.hpp"

#include <filesystem>
#include <iostream>
#include <sstream>
#include <string>
#include <system_error>

#include <gtest/gtest.h>

using namespace bootcounter;

namespace
{

// 把 std::cerr 收起來看，離開時接回去
class CapturedErrors
{
  public:
    CapturedErrors() : before(std::cerr.rdbuf(captured.rdbuf())) {}

    ~CapturedErrors()
    {
        std::cerr.rdbuf(before);
    }

    CapturedErrors(const CapturedErrors&) = delete;
    CapturedErrors& operator=(const CapturedErrors&) = delete;

    bool mention(const std::string& text) const
    {
        return captured.str().find(text) != std::string::npos;
    }

    bool empty() const
    {
        return captured.str().empty();
    }

  private:
    std::ostringstream captured;
    std::streambuf* before;
};

class CounterTest : public testing::Test
{
  protected:
    // 用某一次開機的編號啟動一次服務
    Counter start(const std::string& bootId)
    {
        return Counter(StateFile(file), bootId);
    }

    // 讓 file 沒辦法換成新的內容：暫存檔的位置放一個目錄。
    // 不用拿掉權限的方法，因為用 root 跑測試時擋不住
    void blockWriting()
    {
        std::filesystem::create_directory(dir / "count.tmp");
    }

    void unblockWriting()
    {
        std::filesystem::remove(dir / "count.tmp");
    }

    const TempDir dir;
    const std::filesystem::path file = dir / "count";
    CapturedErrors errors;
};

TEST_F(CounterTest, MissingFileStartsAtOneAndIsSaved)
{
    EXPECT_EQ(start("boot-a").count(), 1);
    EXPECT_EQ(slurp(file), "1 boot-a\n");
    EXPECT_TRUE(errors.empty()) << "第一次啟動是正常的，不用警告";
}

TEST_F(CounterTest, CountsBootsNotStarts)
{
    EXPECT_EQ(start("boot-a").count(), 1);
    EXPECT_EQ(start("boot-b").count(), 2);
    EXPECT_EQ(start("boot-b").count(), 2);
    EXPECT_EQ(start("boot-c").count(), 3);
    EXPECT_EQ(slurp(file), "3 boot-c\n");
}

TEST_F(CounterTest, RestartInTheSameBootDoesNotWrite)
{
    start("boot-a");
    const auto before = inodeOf(file);
    start("boot-a");
    EXPECT_EQ(inodeOf(file), before);
}

TEST_F(CounterTest, DamagedFileIsKeptAndCountingStartsOver)
{
    spill(file, "7 boo");
    EXPECT_EQ(start("boot-b").count(), 1);
    EXPECT_EQ(slurp(file), "1 boot-b\n");
    EXPECT_EQ(slurp(dir / "count.corrupt"), "7 boo");
    EXPECT_TRUE(errors.mention("count.corrupt"));
}

TEST_F(CounterTest, DamagedFileThatCannotBeMovedIsNotOverwritten)
{
    spill(file, "7 boo");
    std::filesystem::create_directories(dir / "count.corrupt/x");
    EXPECT_EQ(start("boot-b").count(), 1);
    EXPECT_EQ(slurp(file), "7 boo");
    EXPECT_FALSE(errors.empty());
}

TEST_F(CounterTest, ResetDoesNotOverwriteADamagedFileEither)
{
    spill(file, "7 boo");
    std::filesystem::create_directories(dir / "count.corrupt/x");
    auto counter = start("boot-b");
    EXPECT_THROW(counter.reset(), std::system_error);
    EXPECT_EQ(counter.count(), 1);
    EXPECT_EQ(slurp(file), "7 boo");

    std::filesystem::remove_all(dir / "count.corrupt");
    EXPECT_EQ(counter.reset(), 1);
    EXPECT_EQ(slurp(file), "0 boot-b\n");
    EXPECT_EQ(slurp(dir / "count.corrupt"), "7 boo");
    // 損壞的只有一次，下次歸零不能把好的檔案也搬走
    EXPECT_EQ(counter.reset(), 0);
    EXPECT_EQ(slurp(dir / "count.corrupt"), "7 boo");
}

TEST_F(CounterTest, UnwritableFileStillCountsThisBoot)
{
    start("boot-a");
    blockWriting();
    EXPECT_EQ(start("boot-b").count(), 2);
    EXPECT_TRUE(errors.mention(file.string()));
    // 沒存成，所以同一次開機再啟動，算出來還是一樣
    EXPECT_EQ(start("boot-b").count(), 2);
    EXPECT_EQ(slurp(file), "1 boot-a\n");
}

TEST_F(CounterTest, UnreadableFileStopsTheServiceAndIsLeftAlone)
{
    std::filesystem::create_directory(file);
    EXPECT_THROW(start("boot-a"), std::system_error);
    EXPECT_TRUE(std::filesystem::is_directory(file));
    EXPECT_EQ(dir.size(), 1);
}

TEST_F(CounterTest, ResetReturnsTheOldCountAndIsSaved)
{
    start("boot-a");
    auto counter = start("boot-b");
    EXPECT_EQ(counter.reset(), 2);
    EXPECT_EQ(counter.count(), 0);
    EXPECT_EQ(slurp(file), "0 boot-b\n");
    EXPECT_EQ(start("boot-b").count(), 0);
    EXPECT_EQ(start("boot-c").count(), 1);
}

TEST_F(CounterTest, ResetThatCannotBeSavedChangesNothing)
{
    start("boot-a");
    auto counter = start("boot-b");
    blockWriting();
    EXPECT_THROW(counter.reset(), std::system_error);
    EXPECT_EQ(counter.count(), 2);
    EXPECT_EQ(slurp(file), "2 boot-b\n");
    unblockWriting();
    EXPECT_EQ(counter.reset(), 2);
    EXPECT_EQ(counter.count(), 0);
}

} // namespace
