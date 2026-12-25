project(
    'boot-counter',
    'cpp',
    default_options: ['cpp_std=c++23', 'warning_level=3', 'werror=true'],
    meson_version: '>=1.1.1',
)

# 計數和存檔。不用 sdbusplus，單元測試只連這一個
counter = static_library(
    'boot-counter-core',
    'src/counter.cpp',
    'src/state.cpp',
    'src/state_file.cpp',
)

if get_option('tests').allowed()
    test(
        'boot-counter',
        executable(
            'boot-counter-test',
            'tests/counter_test.cpp',
            'tests/state_file_test.cpp',
            'tests/state_test.cpp',
            dependencies: dependency('gtest', main: true),
            include_directories: include_directories('src'),
            link_with: counter,
        ),
    )
endif

# 系統裡有 sdbusplus 就用系統的（Yocto 編 image 時是這樣），
# 沒有就照 subprojects/sdbusplus.wrap 下載回來一起編
sdbusplus = dependency('sdbusplus')

if get_option('tests').allowed()
    test(
        'event-loop',
        executable(
            'event-loop-test',
            'tests/event_loop_test.cpp',
            dependencies: [dependency('gtest', main: true), sdbusplus],
            include_directories: include_directories('src'),
        ),
    )
endif

# 產生程式碼的工具。sdbusplus 是下載回來的話，用它附的那一份
sdbuspp = find_program('sdbus++', native: true)
sdbuspp_gen = find_program('sdbus++-gen-meson', native: true)

# 產生的檔案要用 <io/github/poyilee1030/BootCounter/server.hpp> 引用，
# 而 meson 只能產生在 meson.build 自己的目錄，所以目錄要一層一層照介面名稱放
subdir('gen/io/github/poyilee1030/BootCounter')

executable(
    'boot-counter',
    'src/main.cpp',
    generated,
    dependencies: sdbusplus,
    include_directories: include_directories('gen'),
    link_with: counter,
    install: true,
)
