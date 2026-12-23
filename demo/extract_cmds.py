#!/usr/bin/env python3
"""把一章裡「貼上執行」的指令塊原樣印出來，每塊一個 JSON 字串。用法: extract_cmds.py page.html"""
import html, json, re, sys
for kind, body in re.findall(r'<div class="(cmd(?: bmc)?)"><pre>(.*?)</pre></div>', open(sys.argv[1]).read(), re.S):
    print(json.dumps({'where': 'bmc' if 'bmc' in kind else 'pc', 'cmd': html.unescape(body)}, ensure_ascii=False))
