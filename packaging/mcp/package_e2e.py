#!/usr/bin/env python3
"""安装后的端到端验收：在目标环境内用随包解释器走一遍真实链路。

    deepanalyze-mcp python package_e2e.py [--models model_providers.json] [--db database_connections.json]
                                         [--db-host 主机名] [--question "分析问题"] [--base http://127.0.0.1:8300]

流程：管理员初始化与登录 →（可选）保存模型与数据源并做连通测试 → 创建访问令牌 →
复用 mcp_service.smoke 走 MCP 协议（工具列表、表结构、只读查询、完整分析并取回报告与产物）
→ 经管理接口下载报告与图表 → 撤销验收用的令牌。
不传 --models / --db 时只做不依赖外部服务的部分。输出不包含任何密钥；退出码 0 表示全部通过。
"""
from __future__ import annotations

import argparse
import asyncio
import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HEADER = {"x-requested-with": "deepanalyze-mcp"}


class Admin:
    """Management API client with the same session cookie and write guard as the page."""

    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _request(self, method: str, path: str, body=None, timeout: float = 180):
        headers = dict(HEADER)
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        return self.opener.open(request, timeout=timeout)

    def call(self, method: str, path: str, body=None, timeout: float = 180):
        try:
            with self._request(method, path, body, timeout) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method} {path} 返回 {error.code}：{error.read().decode('utf-8', 'replace')[:300]}") from None

    def fetch(self, path: str, timeout: float = 120) -> tuple[int, bytes]:
        try:
            with self._request("GET", path, None, timeout) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


class Report:
    def __init__(self) -> None:
        self.failed = 0

    def step(self, ok: bool, label: str, detail: str = "") -> None:
        if not ok:
            self.failed += 1
        print(f"{'通过' if ok else '失败'}  {label}" + (f"：{detail}" if detail else ""), flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DeepAnalyze MCP 安装后端到端验收")
    parser.add_argument("--base", default="http://127.0.0.1:8300", help="服务根地址")
    parser.add_argument("--data-dir", help="数据目录（首次设置时从中读取一次性令牌）")
    parser.add_argument("--admin-password", default="", help="已有管理员口令；首次设置时作为新口令（至少 8 位）")
    parser.add_argument("--models", help="应用格式的 model_providers.json，保存其中的全部角色")
    parser.add_argument("--db", help="应用格式的 database_connections.json，保存第一个数据源")
    parser.add_argument("--db-host", help="替换数据源的主机名（例如容器内访问宿主数据库）")
    parser.add_argument("--question", default="", help="传入后执行一次完整分析")
    parser.add_argument("--analysis-timeout", type=int, default=1800, help="等待分析完成的秒数")
    args = parser.parse_args(argv)

    report = Report()
    admin = Admin(args.base)

    # ---- 管理员初始化 ----
    state = admin.call("GET", "/admin/api/state")
    password = args.admin_password or "e2e-" + "temporary-password"
    if not state.get("configured"):
        token_file = Path(args.data_dir or "") / "service" / "setup.token"
        if not token_file.is_file():
            print(f"失败  尚未设置管理员口令，且找不到一次性令牌文件：{token_file}")
            return 1
        # 令牌文件是 JSON（{"token": ..., "created_at": ...}）。
        token = json.loads(token_file.read_text(encoding="utf-8")).get("token") or ""
        admin.call("POST", "/admin/api/setup", {"setup_token": token, "password": password})
        report.step(True, "管理员首次设置", f"版本 {state.get('version')}")
    admin.call("POST", "/admin/api/login", {"password": password})
    report.step(admin.call("GET", "/admin/api/session").get("authenticated") is True, "管理员登录")
    try:
        urllib.request.urlopen(urllib.request.Request(f"{admin.base}/admin/api/overview"), timeout=30)
        report.step(False, "未登录不能访问管理接口", "匿名请求返回了 200")
    except urllib.error.HTTPError as error:
        report.step(error.code == 401, "未登录不能访问管理接口", f"HTTP {error.code}")
    overview = admin.call("GET", "/admin/api/overview")
    report.step(overview.get("agent_ready") is True, "分析后端已加载",
                f"监听 {overview['listen']['host']}:{overview['listen']['port']}，账户 {overview.get('owner')}")
    page = admin.fetch("/")
    report.step(page[0] == 200 and b"<div id=\"root\">" in page[1], "管理页可访问", f"HTTP {page[0]}，{len(page[1])} 字节")

    # ---- 模型与数据源 ----
    if args.models:
        roles = json.loads(Path(args.models).read_text(encoding="utf-8")).get("roles") or {}
        saved = admin.call("PUT", "/admin/api/models", {"roles": roles})["config"]
        analysis = saved["roles"]["analysis"]
        provider = next((item for item in analysis["providers"] if item["id"] == analysis["selected_id"]), None)
        report.step(provider is not None, "保存模型配置", f"角色：{', '.join(sorted(saved['roles']))}，分析模型 {provider and provider.get('model')}")
        test = admin.call("POST", "/admin/api/models/test", {"config": provider, "role": "analysis"}, timeout=150)
        report.step(bool(test.get("success")), "模型连通测试", str(test.get("message") or "")[:160])
        masked = all("__KEEP__" in str(item.get("apiKey", "")) or not item.get("apiKey") for item in analysis["providers"])
        report.step(masked, "模型密钥在管理接口中被遮蔽")

    source_id = ""
    if args.db:
        connections = json.loads(Path(args.db).read_text(encoding="utf-8")).get("connections") or []
        connection = dict(connections[0])
        connection["config"] = dict(connection["config"])
        if args.db_host:
            connection["config"]["host"] = args.db_host
        saved_list = admin.call("PUT", "/admin/api/sources", {"connection": connection})["connections"]
        source = next(item for item in saved_list if item["id"] == connection["id"])
        test = admin.call("POST", "/admin/api/sources/test",
                          {"db_type": source["dbType"], "config": source["config"], "source_id": source["id"]}, timeout=180)
        usable = bool(test.get("success")) and test.get("metadata_readable", True) and test.get("query_ok", True)
        report.step(usable, "数据源连通测试", f"{source.get('label')}：{str(test.get('message') or '')[:160]}")
        hidden = all("__KEEP__" in str(value) for key, value in source["config"].items() if key in ("password", "access_key"))
        report.step(hidden, "数据源密码在管理接口中被遮蔽")
        tables = admin.call("POST", "/admin/api/sources/tables", {"source_id": source["id"], "limit": 5})
        report.step(tables.get("success", True) and tables.get("total_available", 0) > 0,
                    "管理页读取表名", f"{tables.get('total_available')} 张表")
        first = (tables.get("tables") or [None])[0]
        if first:
            detail = admin.call("GET", f"/admin/api/sources/{urllib.parse.quote(source['id'])}/table?table={urllib.parse.quote(first['name'])}")
            rows = (detail.get("sample_rows") or {}).get("rows") or []
            report.step(bool(detail.get("columns")), "管理页读取表结构与样例", f"{first['name']}：{len(detail.get('columns') or [])} 个字段，{len(rows)} 行样例")
        source_id = source["id"]
        # 管理页“新增数据源”的流程：不带标识保存，由服务端生成标识；验收后删除这条临时记录。
        fresh = {key: value for key, value in connection.items() if key != "id"}
        fresh["label"] = "验收用临时数据源"
        saved_fresh = admin.call("PUT", "/admin/api/sources", {"connection": fresh})["connections"]
        created = next((item for item in saved_fresh if item.get("label") == "验收用临时数据源"), None)
        report.step(created is not None and bool(created.get("id")), "管理接口新建数据源（不带标识）", f"生成标识 {created and created.get('id')}")
        if created:
            remaining = admin.call("POST", "/admin/api/sources/delete", {"id": created["id"]})["connections"]
            report.step(all(item["id"] != created["id"] for item in remaining), "删除临时数据源")

    # ---- 令牌与 MCP 协议 ----
    created = admin.call("POST", "/admin/api/tokens", {"name": "安装验收"})
    report.step(created.get("token", "").startswith("dam_"), "创建访问令牌", f"ID {created['record']['id']}")

    from mcp_service.smoke import run_checks

    mcp_ok = asyncio.run(run_checks(
        f"{admin.base}/mcp", created["token"], source_id=source_id, question=args.question or "",
        sql="SELECT 1 AS ok" if source_id else "", timeout_seconds=args.analysis_timeout,
    ))
    report.step(mcp_ok, "MCP 协议自检")

    # 运行列表只保留问题的前 200 个字符；只认这次提交的问题对应的那次运行，不拿以前的已完成运行充数。
    wanted = args.question[:200]
    runs = admin.call("GET", "/admin/api/runs?limit=5").get("runs") or []
    completed = next(
        (item for item in runs if item["status"] == "completed" and (not wanted or item["question"] == wanted)), None,
    )
    if completed:
        run_id = completed["run_id"]
        result = admin.call("GET", f"/admin/api/runs/{run_id}/result")
        report.step(bool(result.get("answer_md") or result.get("report_md")), "管理接口读取分析结果",
                    f"答复 {len(result.get('answer_md') or '')} 字，产物 {len(result.get('artifacts') or [])} 个")
        artifacts = result.get("artifacts") or []
        document = next((item for item in artifacts if item.get("format") in ("md", "pdf")), artifacts[0] if artifacts else None)
        if wanted:
            # 提交过分析问题就必须交付成稿：只执行了几步、没有 Markdown 或 PDF 报告，不能算通过。
            names = sorted(item["name"] for item in artifacts if item.get("format") in ("md", "pdf"))
            report.step(bool(names), "生成 Markdown 或 PDF 报告", "、".join(names) if names else "只有过程产物，没有成稿报告")
        if document:
            status, body = admin.fetch(f"/admin/api/runs/{run_id}/artifact?path={urllib.parse.quote(document['path'])}&download=1")
            report.step(status == 200 and len(body) == document["bytes"], "下载报告文件", f"{document['name']}（{len(body)} 字节）")
        image = next((item for item in artifacts if item.get("format") == "png"), None)
        if image:
            status, body = admin.fetch(f"/workspace-files/{urllib.parse.quote(image['path'])}")
            report.step(status == 200 and body[:8] == b"\x89PNG\r\n\x1a\n", "管理页读取图表", image["name"])
        # 报告正文里的图片地址：应用会写成相对路径或本机绝对路径，管理页只认 /workspace-files/…。
        # 只按产物的真实路径取一次，发现不了“报告里写了页面上取不到的地址”，所以逐处核对。
        references = re.findall(r"!\[[^\]]*\]\(([^)\s]+)", result.get("report_md") or "")
        unresolved = [ref for ref in references if not ref.startswith(("/workspace-files/", "data:", "http://", "https://"))]
        local = [ref for ref in references if ref.startswith("/workspace-files/")]
        fetched = 0
        for ref in local:
            try:
                status, _body = admin.fetch(f"{urllib.parse.quote(ref, safe='/%')}?download=1")
            except (urllib.error.URLError, ValueError):
                status = 0
            fetched += status == 200
        report.step(not unresolved and fetched == len(local), "报告里的图片地址都能取到",
                    f"共 {len(references)} 处，未解析 {len(unresolved)} 处，取到 {fetched}/{len(local)} 处"
                    if references else "报告里没有图片引用")
    elif wanted:
        report.step(False, "管理接口读取分析结果", "没有这次问题的已完成运行")
    status, _ = admin.fetch("/workspace-files/../service/tokens.json")
    report.step(status in (401, 404), "文件接口拒绝越界路径", f"HTTP {status}")

    revoked = admin.call("POST", f"/admin/api/tokens/{created['record']['id']}/revoke")
    report.step(bool(revoked.get("record", {}).get("revoked_at")), "撤销验收用的令牌")
    admin.call("POST", "/admin/api/logout")

    print(f"合计：{'全部通过' if report.failed == 0 else f'{report.failed} 项未通过'}")
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
