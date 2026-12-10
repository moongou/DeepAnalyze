"""HTTP 管理接口、鉴权边界、独立端口隔离与 MCP 协议测试。"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from starlette.testclient import TestClient

from mcp_service.admin_auth import SESSION_COOKIE
from mcp_service.app import create_app
from mcp_service.run_manager import RunManager
from mcp_service.services import Services


async def _get_as_server_decodes(app, raw_path: str, headers: list[tuple[bytes, bytes]]) -> tuple[int, bytes]:
    """直接调用应用，路径按真实 HTTP 服务（uvicorn）的做法只解码一次。

    测试客户端会把路径多解码一次，文件名里带“%加两位十六进制”的文件用它验证不了。
    """
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": unquote(raw_path), "raw_path": raw_path.encode("ascii"), "query_string": b"",
        "root_path": "", "headers": headers, "client": ("testclient", 50000), "server": ("testserver", 80),
    }
    chunks: list[bytes] = []
    status = 0

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await asyncio.wait_for(app(scope, receive, send), 30)
    return status, b"".join(chunks)


class FakeAgent:
    def __init__(self) -> None:
        # 业务知识导入：记下接口交来的文件名、知识域和内容；next_import 是下一次导入的结果。
        self.ingested: list[tuple[str, str, bytes]] = []
        self.next_import: dict = {"status": "imported", "entry_count": 1, "warnings": []}

    def analysis_provider(self):
        return {"model": "fake", "baseUrl": "http://127.0.0.1"}

    def data_sources(self, *, mask: bool = True):
        return [{"id": "src-1", "label": "ODPS 测试", "dbType": "maxcompute", "config": {"project": "demo"}}]

    def find_source(self, connections, source_id: str):
        for c in connections:
            if c["id"] == source_id:
                return c
        raise ValueError("not found")

    def knowledge_search(self, query: str, limit: int = 10):
        return [{"title": f"命中:{query}", "snippet": "示例口径"}]

    def knowledge_stats(self) -> dict:
        return {"documents": len(self.ingested), "ready_documents": len(self.ingested), "entries": 0}

    def ingest_knowledge(self, path, namespace: str) -> dict:
        self.ingested.append((Path(path).name, namespace, Path(path).read_bytes()))
        return dict(self.next_import)


class HttpAndMcpTests(unittest.TestCase):
    def _build_services(self, tmp: str) -> Services:
        app_dir = Path(tmp) / "release" / "demo" / "chat"
        app_dir.mkdir(parents=True)
        web_dir = Path(tmp) / "release" / "web"
        web_dir.mkdir(parents=True)
        (web_dir / "index.html").write_text("<!doctype html><html><body>ok</body></html>", encoding="utf-8")
        data_dir = Path(tmp) / "data"
        env = {
            "DEEPANALYZE_MCP_DATA_DIR": str(data_dir),
            "DEEPANALYZE_MCP_WORKER_MODULE": "mcp_service.tests.fake_worker",
        }
        services = Services.create(data_dir=str(data_dir), app_dir=str(app_dir), environ=env)
        services.agent = FakeAgent()
        services.backend_environ = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2]))
        services.runs = RunManager(services)
        return services

    def test_admin_auth_csrf_mcp_protocol_and_workspace_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            services = self._build_services(tmp)
            setup_token = services.admin.ensure_setup_token()
            app = create_app(services, surface="all", web_dir=Path(tmp) / "release" / "web")

            with TestClient(app) as client:
                # 1. 健康检查与管理页
                self.assertEqual(client.get("/healthz").status_code, 200)
                page = client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Content-Security-Policy", page.headers)

                # 2. 未登录无法访问管理接口
                self.assertEqual(client.get("/admin/api/overview").status_code, 401)
                self.assertEqual(client.get("/admin/api/state").json()["configured"], False)

                # 3. 首次设置与登录
                r = client.post("/admin/api/setup", json={"setup_token": setup_token, "password": "admin-password-1"})
                self.assertEqual(r.status_code, 200)
                r = client.post("/admin/api/login", json={"password": "admin-password-1"})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(client.get("/admin/api/overview").status_code, 200)

                # 4. 写操作缺少 CSRF 头应被拒绝
                self.assertEqual(client.post("/admin/api/tokens", json={"name": "t1"}).status_code, 403)
                created = client.post(
                    "/admin/api/tokens",
                    json={"name": "t1"},
                    headers={"x-requested-with": "deepanalyze-mcp"},
                )
                self.assertEqual(created.status_code, 200)
                mcp_token = created.json()["token"]

                # 5. /mcp 鉴权：无令牌/错令牌返回 401
                init_body = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "unittest", "version": "1.0"},
                    },
                }
                headers_json = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
                self.assertEqual(client.post("/mcp", json=init_body, headers=headers_json).status_code, 401)
                self.assertEqual(
                    client.post("/mcp", json=init_body, headers={**headers_json, "Authorization": "Bearer bad"}).status_code,
                    401,
                )

                # 6. 合法令牌初始化、列工具、调 ping 和 search_business_knowledge
                auth_headers = {**headers_json, "Authorization": f"Bearer {mcp_token}"}
                resp_init = client.post("/mcp", json=init_body, headers=auth_headers)
                self.assertEqual(resp_init.status_code, 200)
                self.assertIn("result", resp_init.json())

                resp_tools = client.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                    headers=auth_headers,
                )
                self.assertEqual(resp_tools.status_code, 200)
                tool_names = {t["name"] for t in resp_tools.json()["result"]["tools"]}
                self.assertTrue({"ping", "start_analysis", "get_analysis_status", "list_data_sources", "query_data"} <= tool_names)

                resp_ping = client.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "ping", "arguments": {}}},
                    headers=auth_headers,
                )
                self.assertEqual(resp_ping.status_code, 200)
                ping_payload = json.loads(resp_ping.json()["result"]["content"][0]["text"])
                self.assertEqual(ping_payload["service"], "deepanalyze-mcp")
                self.assertTrue(ping_payload["agent_ready"])

                # 7. /workspace-files 权限与目录穿越检查
                sample = services.settings.workspace_dir / "mcp" / "s1" / "hello.txt"
                sample.parent.mkdir(parents=True, exist_ok=True)
                sample.write_text("hello", encoding="utf-8")
                self.assertEqual(client.get("/workspace-files/mcp/s1/hello.txt").status_code, 200)
                # 文件名里本来就带“%加两位十六进制”时：页面只编码一次，服务端也只解码一次。
                # 测试客户端会多解码一次，所以按真实 HTTP 服务的做法直接调用应用。
                (sample.parent / "a%20b.txt").write_text("percent", encoding="utf-8")
                cookie = client.cookies.get(SESSION_COOKIE)
                status, body = asyncio.run(_get_as_server_decodes(
                    app, "/workspace-files/mcp/s1/a%2520b.txt", [(b"cookie", f"{SESSION_COOKIE}={cookie}".encode())]))
                self.assertEqual((status, body), (200, b"percent"))
                self.assertEqual(asyncio.run(_get_as_server_decodes(
                    app, "/workspace-files/mcp/s1/a%2520b.txt", [(b"cookie", b"da_mcp_admin=forged")])), (401, b"Unauthorized"))
                # 越界路径不得读取
                self.assertEqual(client.get("/workspace-files/../../settings.json").status_code, 404)

                # 登出后匿名无法访问工作区文件，但 Bearer 令牌可以
                client.post("/admin/api/logout", headers={"x-requested-with": "deepanalyze-mcp"})
                self.assertEqual(client.get("/workspace-files/mcp/s1/hello.txt").status_code, 401)
                self.assertEqual(
                    client.get("/workspace-files/mcp/s1/hello.txt", headers={"Authorization": f"Bearer {mcp_token}"}).status_code,
                    200,
                )

    def test_split_port_surface_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            services = self._build_services(tmp)
            mcp_only = create_app(services, surface="mcp", web_dir=Path(tmp) / "release" / "web")
            admin_only = create_app(services, surface="admin", web_dir=Path(tmp) / "release" / "web")

            with TestClient(mcp_only) as c_mcp:
                self.assertEqual(c_mcp.get("/healthz").status_code, 200)
                # 独立 MCP 端口不提供管理接口
                self.assertEqual(c_mcp.get("/admin/api/state").status_code, 404)

            with TestClient(admin_only) as c_admin:
                self.assertEqual(c_admin.get("/healthz").status_code, 200)
                self.assertEqual(c_admin.get("/admin/api/state").status_code, 200)
                # 独立管理端口不挂载 /mcp
                self.assertEqual(c_admin.post("/mcp", json={}).status_code, 404)

    def test_knowledge_upload_contract(self):
        """管理页的单文件导入：内容原样交给导入器，失败如实报错，暂存文件用完即清。"""
        content = "表名,字段名,数据类型,代码枚举,精度\nT_A,CODE,CHAR(3),001,0\n".encode("utf-8-sig")
        headers = {"x-requested-with": "deepanalyze-mcp"}
        with tempfile.TemporaryDirectory() as tmp:
            services = self._build_services(tmp)
            agent = services.agent
            setup_token = services.admin.ensure_setup_token()
            app = create_app(services, surface="all", web_dir=Path(tmp) / "release" / "web")
            staging = services.service_dir / "cache" / "uploads"

            def upload(filename="dictionary.csv", data=content, **form):
                return client.post(
                    "/admin/api/knowledge/ingest", headers=headers, data=form, files={"file": (filename, data, "text/csv")},
                )

            with TestClient(app) as client:
                # 未登录时到不了导入器
                self.assertEqual(upload().status_code, 401)
                self.assertEqual(agent.ingested, [])

                self.assertEqual(client.post(
                    "/admin/api/setup", json={"setup_token": setup_token, "password": "admin-password-1"},
                ).status_code, 200)
                self.assertEqual(client.post("/admin/api/login", json={"password": "admin-password-1"}).status_code, 200)
                # 登录后缺少请求头校验（跨站表单）同样到不了导入器
                self.assertEqual(client.post(
                    "/admin/api/knowledge/ingest", files={"file": ("dictionary.csv", content, "text/csv")},
                ).status_code, 403)
                self.assertEqual(agent.ingested, [])

                # 1. 成功：内容原样、知识域缺省为 default，暂存目录用完即清
                created = upload()
                self.assertEqual(created.status_code, 200, created.text)
                self.assertEqual(created.json()["file"], "dictionary.csv")
                self.assertEqual(created.json()["result"]["status"], "imported")
                self.assertEqual(created.json()["stats"]["documents"], 1)
                self.assertEqual(agent.ingested, [("dictionary.csv", "default", content)])
                self.assertEqual(list(staging.iterdir()), [])

                # 2. 指定知识域（去掉首尾空白）；上传文件名带路径时只按文件名处理，不建子目录
                #    （测试客户端会自动把文件名裁成文件名部分，这里手工拼请求体才能送上带路径的文件名）
                boundary = "unittest-boundary"
                body = (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="namespace"\r\n\r\n  口径  \r\n'
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="C:\\fakepath\\rules.md"\r\n'
                    "Content-Type: text/markdown\r\n\r\n金额汇总前必须核对币种\r\n"
                    f"--{boundary}--\r\n"
                ).encode("utf-8")
                named = client.post(
                    "/admin/api/knowledge/ingest", content=body,
                    headers={**headers, "content-type": f"multipart/form-data; boundary={boundary}"},
                )
                self.assertEqual(named.status_code, 200, named.text)
                self.assertEqual(agent.ingested[-1][:2], ("rules.md", "口径"))
                self.assertEqual(Path(named.json()["file"]).name, "rules.md")

                # 3. 应用报失败：返回 400 和应用给出的原因，不当作导入成功
                for status in ("failed", "needs_conversion", "something-new"):
                    agent.next_import = {"status": status, "entry_count": 0, "warnings": [], "error": "应用给出的原因"}
                    failed = upload("broken.xlsx", b"not a workbook")
                    self.assertEqual(failed.status_code, 400, status)
                    self.assertEqual(failed.json()["error"], "应用给出的原因")
                agent.next_import = {"status": "failed", "entry_count": 0, "warnings": [], "error": ""}
                self.assertEqual(upload("broken.xlsx", b"not a workbook").json()["error"], "文件导入失败，请检查文件格式后重试。")

                # 4. 没选文件、文件名无效、超过上限：都不交给导入器
                before = len(agent.ingested)
                self.assertIn("请选择要导入的文件", client.post(
                    "/admin/api/knowledge/ingest", headers=headers, data={"namespace": "x"},
                ).json()["error"])
                self.assertIn("文件名无效", upload("..", b"x").json()["error"])
                with mock.patch("mcp_service.admin_config_api.MAX_UPLOAD_BYTES", 16):
                    self.assertEqual(upload("big.csv", b"x" * 17).status_code, 400)
                self.assertEqual(len(agent.ingested), before)
                self.assertEqual(list(staging.iterdir()), [])

                # 5. 导入器抛出的 ValueError（例如知识域名称不合法）按请求错误展示
                with mock.patch.object(agent, "ingest_knowledge", side_effect=ValueError("知识域名称不能为空且最多为 100 个字符。")):
                    rejected = upload()
                self.assertEqual(rejected.status_code, 400)
                self.assertEqual(rejected.json()["error"], "知识域名称不能为空且最多为 100 个字符。")
                self.assertEqual(list(staging.iterdir()), [])

                # 6. 知识库目录服务账户读写不了（例如带入的目录没有改属主）：说明原因和处理办法，不是“服务内部错误”
                unreadable = (
                    PermissionError(13, "Permission denied"),
                    sqlite3.OperationalError("unable to open database file"),
                    sqlite3.OperationalError("attempt to write a readonly database"),
                )
                for failure in unreadable:
                    with self.subTest(failure=repr(failure)), mock.patch.object(agent, "knowledge_stats", side_effect=failure), \
                            mock.patch.object(agent, "knowledge_search", side_effect=failure), \
                            mock.patch.object(agent, "ingest_knowledge", side_effect=failure):
                        for path in ("/admin/api/knowledge", "/admin/api/knowledge/search?q=x"):
                            blocked = client.get(path, headers=headers)
                            self.assertEqual(blocked.status_code, 400)
                            self.assertIn("改归服务账户所有", blocked.json()["error"])
                        self.assertEqual(upload().status_code, 400)
                        self.assertEqual(list(staging.iterdir()), [])
                # 其他数据库错误仍然按内部错误处理，不被这次映射掩盖
                with mock.patch.object(agent, "knowledge_stats", side_effect=sqlite3.OperationalError("no such table: entries")):
                    self.assertEqual(client.get("/admin/api/knowledge", headers=headers).status_code, 500)


if __name__ == "__main__":
    unittest.main()
