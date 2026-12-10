#!/usr/bin/env python3
"""演练用：经管理接口请求“重启服务”，等新的服务进程恢复。

    deepanalyze-mcp python /tools/in_page_restart.py <服务根地址> <管理员口令>

服务收到请求后自行退出，由 systemd 或启动器的监督进程重新拉起。本脚本只负责发出请求并等到
新的进程就绪；监督方是否保持不变由调用它的演练脚本核对。退出码 0 表示恢复。

恢复的判定：请求之后先观察到服务中断（连不上），随后再次读到运行时长；或者不经过中断、
但运行时长比请求之前短。服务进程退出后监督方会等几秒再拉起，启动也要几秒，所以中断一定能观察到。
"""
from __future__ import annotations

import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 64
    base = argv[0].rstrip("/")
    header = {"x-requested-with": "deepanalyze-mcp", "Content-Type": "application/json"}
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(method: str, path: str, body=None) -> dict:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(base + path, data=data, method=method, headers=header)
        with opener.open(request, timeout=30) as response:
            return json.loads(response.read() or b"null")

    def uptime() -> int:
        with urllib.request.urlopen(base + "/healthz", timeout=5) as response:
            return int(json.load(response)["uptime_seconds"])

    call("POST", "/admin/api/login", {"password": argv[1]})
    try:
        before = uptime()
    except (urllib.error.URLError, OSError):
        before = None
    call("POST", "/admin/api/service/restart")
    interrupted = before is None
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        time.sleep(1)
        try:
            after = uptime()
        except (urllib.error.URLError, OSError):
            interrupted = True  # 重启期间连不上属正常
            continue
        if interrupted or after < before:
            print(f"服务已恢复：此前已运行 {before} 秒，现在 {after} 秒")
            return 0
    print("管理页请求重启后，服务在 300 秒内没有恢复", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
