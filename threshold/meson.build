project(
    'threshold',
    'cpp',
    # 和 OpenBMC 的專案一樣：C++23，warning_level=3 是 -Wall -Wextra -Wpedantic，
    # werror 把警告當成錯誤
    default_options: ['cpp_std=c++23', 'warning_level=3', 'werror=true'],
    meson_version: '>=1.1.1',
)

here = include_directories('.')

# 用 C++98 編，保證經典版真的沒用到新語法
classic = static_library(
    'threshold-classic',
    'classic/threshold.cpp',
    override_options: ['cpp_std=c++98'],
)

modern = static_library('threshold-modern', 'modern/threshold.cpp')

test(
    'threshold',
    executable(
        'threshold-test',
        'tests/threshold_test.cpp',
        'tests/subjects.cpp',
        'tests/subject_classic.cpp',
        'tests/subject_modern.cpp',
        dependencies: dependency('gtest', main: true),
        include_directories: here,
        link_with: [classic, modern],
    ),
)

# 自己餵溫度進去看結果：printf '79\n81\n' | build/threshold-replay 80 2
executable(
    'threshold-replay',
    'examples/replay.cpp',
    include_directories: here,
    link_with: modern,
)
