echo '@@BLOCK 0 sudo apt install g++ meson libgtest-dev'
sudo apt install g++ meson libgtest-dev
echo "@@EXIT $?"
echo '@@BLOCK 1 meson setup build threshold'
meson setup build threshold
meson compile -C build threshold-replay
echo "@@EXIT $?"
echo '@@BLOCK 2 printf %s\n 79.8 80.1 79.7 80.2 79.9 80.0 79.6 77.5 > /tmp/noisy.txt'
printf '%s\n' 79.8 80.1 79.7 80.2 79.9 80.0 79.6 77.5 > /tmp/noisy.txt
build/threshold-replay 80 2 < /tmp/noisy.txt
build/threshold-replay 80 0 < /tmp/noisy.txt
echo "@@EXIT $?"
echo '@@BLOCK 3 sed -i s/reading >= threshold.value/reading > threshold.value/ thres'
sed -i 's/reading >= threshold.value/reading > threshold.value/' threshold/modern/threshold.hpp
meson compile -C build threshold-replay
git checkout threshold/modern/threshold.hpp
echo "@@EXIT $?"
echo '@@BLOCK 4 meson compile -C build'
meson compile -C build
build/threshold-test --gtest_brief=1
echo "@@EXIT $?"
echo '@@BLOCK 5 build/threshold-test --gtest_filter=*InsideHysteresis*'
build/threshold-test --gtest_filter='*InsideHysteresis*'
echo "@@EXIT $?"
echo '@@BLOCK 6 try_bug() {'
try_bug() {
  g++ -std=c++23 -g -fsanitize=address,undefined -Ithreshold \
    threshold/bugs/$1.cpp -o /tmp/bug && /tmp/bug
}
echo "@@EXIT $?"
echo '@@BLOCK 7 try_bug copy/classic'
try_bug copy/classic
echo "@@EXIT $?"
echo '@@BLOCK 8 try_bug copy/modern'
try_bug copy/modern
echo "@@EXIT $?"
echo '@@BLOCK 9 try_bug leak/classic'
try_bug leak/classic
echo "@@EXIT $?"
echo '@@BLOCK 10 try_bug leak/modern'
try_bug leak/modern
echo "@@EXIT $?"
echo '@@BLOCK 11 try_bug callback/classic'
try_bug callback/classic
try_bug callback/modern
echo "@@EXIT $?"
echo '@@BLOCK 12 cat > /tmp/lambda.cpp <<EOF'
cat > /tmp/lambda.cpp <<'EOF'
#include <cstdio>
#include <functional>

// 1. 函式指標：資料只能用 void* 帶進去
bool over(double t, void* context) { return t >= *static_cast<double*>(context); }

// 2. functor：有 operator() 的物件，資料放在成員
struct Over
{
    double limit;
    bool operator()(double t) const { return t >= limit; }
};

int main()
{
    double limit = 80;
    auto lambda = [limit](double t) { return t >= limit; }; // 3. lambda
    std::printf("%d %d %d\n", over(85, &limit), Over{limit}(85), lambda(85));
    std::printf("大小 %zu %zu\n", sizeof(Over), sizeof(lambda));

    std::function<bool(double)> any = lambda;
    limit = 90;
    std::printf("limit 改成 90 之後，85 還是 %d\n", any(85));
}
EOF
g++ -std=c++23 /tmp/lambda.cpp -o /tmp/lambda && /tmp/lambda
echo "@@EXIT $?"
echo '@@BLOCK 13 try_bug lifetime/modern'
try_bug lifetime/modern
echo "@@EXIT $?"
echo '@@BLOCK 14 try_bug lifetime/fixed'
try_bug lifetime/fixed
echo "@@EXIT $?"
echo '@@BLOCK 15 try_bug wrong_type/classic'
try_bug wrong_type/classic
try_bug wrong_type/modern
echo "@@EXIT $?"
echo '@@BLOCK 16 try_bug unchecked/classic'
try_bug unchecked/classic
try_bug unchecked/modern
echo "@@EXIT $?"
echo '@@BLOCK 17 try_bug unchecked/dereference'
try_bug unchecked/dereference
echo "@@EXIT $?"
echo '@@BLOCK 18 try_bug lifetime/string_view'
try_bug lifetime/string_view
echo "@@EXIT $?"
echo '@@BLOCK 19 scripts/accept-step02.sh 2> /dev/null'
scripts/accept-step02.sh 2> /dev/null
echo "@@EXIT $?"
echo '@@BLOCK 20 g++ -std=c++98 -Os -c threshold/classic/threshold.cpp -o /tmp/classic.'
g++ -std=c++98 -Os -c threshold/classic/threshold.cpp -o /tmp/classic.o
g++ -std=c++23 -Os -c threshold/modern/threshold.cpp -o /tmp/modern.o
size /tmp/classic.o /tmp/modern.o
echo "@@EXIT $?"
