tools/sensor-path 42
python3 - <<'P'
import base64, io
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome"); c = b.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); g = c.new_page()
    g.goto("https://127.0.0.1:2443/"); g.wait_for_timeout(8000)
    print("@@TEXT login", " | ".join(g.inner_text("body").split("\n"))[:400])
    g.fill('input[type="text"]', "root"); g.fill('input[type="password"]', "0penBmc"); g.keyboard.press("Enter"); g.wait_for_timeout(15000)
    print("@@TEXT home", g.url, " | ".join(g.inner_text("body").split("\n"))[:600])
    g.goto("https://127.0.0.1:2443/#/hardware-status/sensors"); g.wait_for_timeout(12000)
    print("@@TEXT sensors", g.url, " | ".join(g.inner_text("body").split("\n"))[:900])
    d = base64.b64encode(g.screenshot(type="jpeg", quality=60)).decode()
    for i in range(0, len(d), 3000): print("@@I 0", d[i:i+3000])
P
