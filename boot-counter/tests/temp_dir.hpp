#pragma once

#include <stdlib.h>
#include <sys/stat.h>

#include <filesystem>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>

// 每一條測試一個自己的目錄，離開時整個刪掉
class TempDir
{
  public:
    TempDir()
    {
        std::string name =
            std::filesystem::temp_directory_path() / "boot-counter-XXXXXX";
        if (mkdtemp(name.data()) == nullptr)
        {
            throw std::runtime_error("mkdtemp");
        }
        dir = name;
    }

    ~TempDir()
    {
        std::filesystem::remove_all(dir);
    }

    TempDir(const TempDir&) = delete;
    TempDir& operator=(const TempDir&) = delete;

    std::filesystem::path operator/(const std::string& name) const
    {
        return dir / name;
    }

    // 目錄裡有幾個東西，用來確認沒有留下暫存檔
    auto size() const
    {
        return std::distance(std::filesystem::directory_iterator(dir), {});
    }

  private:
    std::filesystem::path dir;
};

inline std::string slurp(const std::filesystem::path& path)
{
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), {}};
}

inline void spill(const std::filesystem::path& path, const std::string& text)
{
    std::ofstream(path, std::ios::binary) << text;
}

// 檔案系統給這個檔案的編號。改名換上新檔案，編號就會變；原地改寫不會
inline ino_t inodeOf(const std::filesystem::path& path)
{
    struct stat info = {};
    if (stat(path.c_str(), &info) != 0)
    {
        throw std::runtime_error("stat " + path.string());
    }
    return info.st_ino;
}
