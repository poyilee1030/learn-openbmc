#include "app.hpp"
#include "async_resp.hpp"
#include "boot_counter.hpp"
#include "error_messages.hpp"
#include "http_request.hpp"
#include "redfish.hpp"
#include <boost/beast/http/verb.hpp>
#include <functional>
#include <iostream>
#include <memory>
#include <string>
#include <gtest/gtest.h>
namespace redfish
{
namespace
{
using Callback = std::function<void(const boost::system::error_code&, const uint64_t&)>;
Callback later;

void byValue(const std::shared_ptr<bmcweb::AsyncResp>& asyncResp)
{
    later = std::bind_front(afterGetBootCount, asyncResp);
}
void byReference(const std::shared_ptr<bmcweb::AsyncResp>& asyncResp)
{
    later = [&asyncResp](const boost::system::error_code& ec, const uint64_t& count) {
        afterGetBootCount(asyncResp, ec, count);
    };
}
void request(void (*handler)(const std::shared_ptr<bmcweb::AsyncResp>&))
{
    auto asyncResp = std::make_shared<bmcweb::AsyncResp>();
    asyncResp->res.setCompleteRequestHandler([](crow::Response& res) {
        std::cout << "送出：" << res.jsonValue.dump() << std::endl;
    });
    handler(asyncResp);
    std::cout << "handler 回來了，use_count " << asyncResp.use_count() << std::endl;
}
TEST(Life, Value)
{
    request(byValue);
    std::cout << "D-Bus 回答了" << std::endl;
    later({}, 3);
    std::cout << "callback 做完了" << std::endl;
    later = nullptr;
}
TEST(Life, Reference)
{
    request(byReference);
    std::cout << "D-Bus 回答了" << std::endl;
    later({}, 3);
    later = nullptr;
}
TEST(Lost, MainErrorSurvivesTheOemRoute)
{
    std::error_code ec;
    App app;
    RedfishService service(app);
    REDFISH_SUB_ROUTE<"/foo/<str>/#/Oem">(service, HttpVerb::Get)(
        [](const SubRequest&, const std::shared_ptr<bmcweb::AsyncResp>&, const std::string&) {});
    unsigned result = 0;
    std::string body;
    {
        auto req = std::make_shared<crow::Request>(
            crow::Request::Body{boost::beast::http::verb::get, "/foo/bar", 11}, ec);
        auto asyncResp = std::make_shared<bmcweb::AsyncResp>();
        asyncResp->res.setCompleteRequestHandler([&](crow::Response& res) {
            result = res.resultInt();
            body = res.jsonValue.dump();
        });
        service.handleSubRoute(*req, asyncResp);
        messages::internalError(asyncResp->res);
    }
    std::cout << result << " " << body.substr(0, 60) << std::endl;
    EXPECT_EQ(result, 500U);
}
} // namespace
} // namespace redfish
