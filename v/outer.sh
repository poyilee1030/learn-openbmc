echo '@@BLOCK 1'
sudo apt install qemu-system-arm sshpass curl
scripts/boot-bmc.sh ~/openbmc-lab/build/romulus-learn.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 6'
sudo apt install git curl g++ meson cmake pkg-config \
  libssl-dev libpam0g-dev libsystemd-dev zlib1g-dev \
  python3-yaml python3-mako python3-inflection python3-jsonschema
scripts/test-bmcweb.sh ~/openbmc-lab/bmcweb
echo "@@EXIT $?"
echo '@@BLOCK 7'
sudo apt install squashfs-tools
tools/image-diff ~/openbmc-lab/build/romulus.static.mtd \
  ~/openbmc-lab/build/romulus-learn.static.mtd | grep -E '^(不同|只在後者|檔案系統)'
echo "@@EXIT $?"
echo '@@BLOCK 8'
cat > /tmp/life.cpp << 'END'
#include <functional>
#include <iostream>
#include <memory>
#include <string>
struct AsyncResp { // bmcweb 的也是這樣：解構的時候才把回應送出去
    std::string json = "{}";
    ~AsyncResp() { std::cout << "送出 " << json << std::endl; }
};
std::function<void(int)> waiting; // 把 callback 收著，等一下才呼叫

void handler(const std::shared_ptr<AsyncResp>& asyncResp) {
#ifdef BUG
    waiting = [&asyncResp](int count) { // 只記得變數在哪裡
#else
    waiting = [asyncResp](int count) { // 複製一份，多一個人握著
#endif
        asyncResp->json = "{BootCount: " + std::to_string(count) + "}";
    };
}
int main() {
    {
        auto asyncResp = std::make_shared<AsyncResp>();
        handler(asyncResp);
        std::cout << "handler 做完，有 " << asyncResp.use_count() << " 個人握著" << std::endl;
    } // 離開這裡，main 就放手了
    std::cout << "D-Bus 回答了" << std::endl;
    waiting(3);
    waiting = nullptr; // 用完的 callback 會被丟掉
}
END
OPT="-std=c++23 -Wall -Wextra -g -fsanitize=address"
g++ $OPT /tmp/life.cpp -o /tmp/life && /tmp/life
echo ----
g++ $OPT -DBUG /tmp/life.cpp -o /tmp/life-bug && /tmp/life-bug 2>&1 | grep -v -e '^=*$' | cut -c 1-88 | head -n 4
echo "@@EXIT $?"
echo '@@BLOCK 13'
scripts/accept-step11.sh qemu-system-arm \
  ~/openbmc-lab/build/romulus-learn.static.mtd 2> /dev/null | tail -n 9
echo "@@EXIT $?"
