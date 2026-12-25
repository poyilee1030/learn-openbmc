# 讀 YAML，產生 C++。這一步就像 Qt 的 moc：先產生程式碼，再一起編譯
yaml = meson.project_source_root() / 'yaml'
name = 'io/github/poyilee1030/BootCounter'

generated = custom_target(
    'BootCounter-cpp',
    input: [
        yaml / name + '.interface.yaml',
        yaml / name + '.errors.yaml',
    ],
    # 它還會產生 client.hpp 和 aserver.hpp，這裡用不到，所以沒有列
    output: ['common.hpp', 'server.hpp', 'server.cpp', 'error.hpp', 'error.cpp'],
    command: [
        sdbuspp_gen,
        '--command',
        'cpp',
        '--tool',
        sdbuspp,
        '--directory',
        yaml,
        '--output',
        meson.current_build_dir(),
        name,
    ],
)
