#include "state.hpp"

#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include <gtest/gtest.h>

using namespace bootcounter;

namespace
{

constexpr auto maxCount = std::numeric_limits<std::uint64_t>::max();

TEST(OnStart, FirstEverStartIsBootNumberOne)
{
    EXPECT_EQ(onStart(std::nullopt, "boot-a"), (State{1, "boot-a"}));
}

TEST(OnStart, NewBootAddsOne)
{
    EXPECT_EQ(onStart(State{7, "boot-a"}, "boot-b"), (State{8, "boot-b"}));
}

TEST(OnStart, RestartInTheSameBootChangesNothing)
{
    EXPECT_EQ(onStart(State{7, "boot-a"}, "boot-a"), (State{7, "boot-a"}));
}

TEST(OnStart, ResetInThisBootSurvivesARestart)
{
    EXPECT_EQ(onStart(State{0, "boot-a"}, "boot-a"), (State{0, "boot-a"}));
    EXPECT_EQ(onStart(State{0, "boot-a"}, "boot-b"), (State{1, "boot-b"}));
}

TEST(OnStart, StopsAtTheLargestNumberInsteadOfWrappingToZero)
{
    EXPECT_EQ(onStart(State{maxCount, "boot-a"}, "boot-b"),
              (State{maxCount, "boot-b"}));
}

TEST(Text, IsOneLine)
{
    EXPECT_EQ(toText({7, "boot-a"}), "7 boot-a\n");
}

TEST(Text, ComesBackTheSame)
{
    for (const auto& state :
         {State{0, "x"}, State{42, "0f7a1c9e-3c5d-4b8e-9d55-6f1b2a3c4d5e"},
          State{maxCount, "boot-a"}})
    {
        EXPECT_EQ(fromText(toText(state)), state);
    }
}

TEST(Text, RefusesAnythingThatIsNotExactlyThatLine)
{
    using namespace std::string_view_literals;
    const std::vector<std::string_view> damaged{
        ""sv,
        "\n"sv,
        "7"sv,
        "7\n"sv,
        "7 \n"sv,
        " boot-a\n"sv,
        "7 boot-a"sv,     // 少了最後的換行：檔案被截斷
        "7 boot-a\n\n"sv, // 後面還有東西
        "7 boot-a\n7 boot-a\n"sv,
        "7 boot-a extra\n"sv,
        "7  boot-a\n"sv,
        " 7 boot-a\n"sv,
        "-1 boot-a\n"sv,
        "+7 boot-a\n"sv,
        "0x7 boot-a\n"sv,
        "7.5 boot-a\n"sv,
        "seven boot-a\n"sv,
        "18446744073709551616 boot-a\n"sv, // 比最大值多 1
        "\0\0\0\0\0\0\0\0\0\n"sv, // 斷電後常見：長度對，內容全是 0
        "7 \0\0\0\0\n"sv,
        "7 boot\ta\n"sv,
    };
    for (const auto text : damaged)
    {
        EXPECT_EQ(fromText(text), std::nullopt) << "[" << text << "]";
    }
}

} // namespace
