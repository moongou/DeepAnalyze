"""表描述在 MCP 服务里的接入：桥接层在进程内复用应用的接口，管理接口原样转交，业务知识检索带出表描述。"""
from __future__ import annotations

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

from starlette.testclient import TestClient

from mcp_service import agent_bridge
from mcp_service.agent_bridge import AgentBridge, AgentError, app_json_request, multipart_body, response_detail
from mcp_service.app import create_app
from mcp_service.run_manager import RunManager
from mcp_service.services import Services

DESCRIPTION = {
    "name": "customs_declarations", "business_name": "报关单表", "aliases": [], "summary": "报关金额统计的主表。",
    "grain": "一行是一票报关单。", "caliber": "只统计 status 为 cleared 的报关单。", "caveats": "", "status": "confirmed",
    "fields": [{"name": "status", "meaning": "状态", "codes": "cleared 已结关"}],
    "links": [{"source_id": "src-1", "physical": "cus.customs_declarations", "label": "ODPS 测试", "manual": False}],
}


async def echo_app(scope, receive, send):
    """最小的 ASGI 应用：把收到的请求原样回成 JSON；路径以 /bad 结尾时返回应用接口出错时的形状。"""
    body = b""
    while True:
        message = await receive()
        body += message.get("body", b"")
        if not message.get("more_body"):
            break
    headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
    status = 200
    payload: dict = {"method": scope["method"], "path": scope["path"], "query": scope["query_string"].decode("utf-8"),
                     "headers": headers, "body": body.decode("utf-8")}
    if scope["path"].endswith("/bad"):
        status, payload = 422, {"detail": "表名不能为空。"}
    elif scope["path"].endswith("/invalid"):
        status, payload = 422, {"detail": [{"msg": "Input should be a valid string", "loc": ["body", "name"]}]}
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if scope["path"].endswith("/odd"):
        status, raw = 500, b""
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode("ascii"))]})
    await send({"type": "http.response.body", "body": raw})


class FakeBackend:
    def __init__(self) -> None:
        self.app = echo_app

    @staticmethod
    def create_jwt_token(username: str) -> str:
        return f"token-for-{username}"


class DescriptionRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bridge = AgentBridge(FakeBackend(), SimpleNamespace(settings=SimpleNamespace(owner="rfg")))

    def test_request_is_sent_in_process_with_the_owner_token(self):
        echoed = self.bridge.description_request("GET", "/tables", query="q=%E8%88%B1%E5%8D%95&limit=5")
        self.assertEqual((echoed["method"], echoed["path"], echoed["query"]), ("GET", "/api/table-descriptions/tables", "q=%E8%88%B1%E5%8D%95&limit=5"))
        self.assertEqual(echoed["headers"]["authorization"], "Bearer token-for-rfg")
        self.assertEqual(echoed["headers"]["content-type"], "application/json")

        echoed = self.bridge.description_request("PATCH", "/tables/t-1", json_body={"name": "a", "caliber": "只算已结关"})
        self.assertEqual((echoed["method"], echoed["path"], echoed["body"]), ("PATCH", "/api/table-descriptions/tables/t-1", json.dumps({"name": "a", "caliber": "只算已结关"}, ensure_ascii=False)))
        # 返回值里的数据不会被转成字符串或浮点
        self.assertIsInstance(echoed, dict)

    def test_upload_is_rebuilt_as_multipart_for_the_app(self):
        echoed = self.bridge.description_request("POST", "/documents", files=[("报关说明.docx", b"PK\x03\x04docx"), ('a"b.txt', "文字".encode("utf-8"))])
        self.assertTrue(echoed["headers"]["content-type"].startswith("multipart/form-data; boundary="))
        self.assertIn('name="files"; filename="报关说明.docx"', echoed["body"])
        self.assertIn('filename="a\'b.txt"', echoed["body"])
        self.assertIn("PK\x03\x04docx", echoed["body"])
        with self.assertRaises(AgentError):
            self.bridge.description_request("GET", "/documents", files=[("a.txt", b"a")])
        with self.assertRaises(AgentError):
            self.bridge.description_request("POST", "/documents", files=[("a.txt", b"a")], json_body={"x": 1})
        with self.assertRaises(AgentError):
            self.bridge.description_request("PUT", "/settings", json_body={})

    def test_app_errors_keep_their_explanation(self):
        with self.assertRaisesRegex(AgentError, "表名不能为空。"):
            self.bridge.description_request("POST", "/bad", json_body={})
        with self.assertRaisesRegex(AgentError, "Input should be a valid string"):
            self.bridge.description_request("POST", "/invalid", json_body={})
        self.assertEqual(response_detail({"detail": ""}), "应用接口没有接受这次请求。")
        self.assertEqual(response_detail(None), "应用接口没有接受这次请求。")

    def test_multipart_body_and_direct_call(self):
        body, content_type = multipart_body([("a.csv", b"x,y")])
        self.assertTrue(content_type.startswith("multipart/form-data; boundary=----deepanalyze"))
        self.assertTrue(body.endswith(b"--\r\n"))
        self.assertEqual(body.count(b'name="files"'), 1)
        with self.assertRaisesRegex(AgentError, "HTTP 500"):
            app_json_request(echo_app, "GET", "/odd", "t")
        self.assertEqual(agent_bridge.json_safe({"a": {1, 2}}), {"a": [1, 2]})

    def test_search_maps_descriptions_to_hits(self):
        page = {"total": 1, "items": [DESCRIPTION]}
        with mock.patch.object(self.bridge, "description_request", return_value=page) as request:
            hits = self.bridge.description_search("报关单", 10)
        request.assert_called_once_with("GET", "/tables", query="q=%E6%8A%A5%E5%85%B3%E5%8D%95&limit=10&offset=0")
        self.assertEqual(hits, [{
            "type": "table_description", "table": "customs_declarations", "status": "confirmed", "business_name": "报关单表",
            "aliases": [], "summary": "报关金额统计的主表。", "grain": "一行是一票报关单。",
            "caliber": "只统计 status 为 cleared 的报关单。", "caveats": "",
            "fields": [{"name": "status", "meaning": "状态", "codes": "cleared 已结关"}],
            "physical_tables": ["ODPS 测试 › cus.customs_declarations"],
        }])


class FakeAgent:
    def __init__(self) -> None:
        self.requests: list[tuple] = []

    def analysis_provider(self):
        return {"model": "fake", "baseUrl": "http://127.0.0.1"}

    def data_sources(self, *, mask: bool = True):
        return []

    def knowledge_search(self, query: str, limit: int = 10):
        return [{"title": f"命中:{query}"}]

    def knowledge_stats(self) -> dict:
        return {}

    def description_request(self, method, path, *, query="", json_body=None, files=None):
        self.requests.append((method, path, query, json_body, files))
        return {"success": True, "method": method, "path": path, "items": [DESCRIPTION]}

    def description_search(self, query: str, limit: int):
        return [{"type": "table_description", "table": "customs_declarations"}]


class DescriptionRouteTests(unittest.TestCase):
    def _services(self, tmp: str) -> Services:
        app_dir = Path(tmp) / "release" / "demo" / "chat"
        app_dir.mkdir(parents=True)
        web_dir = Path(tmp) / "release" / "web"
        web_dir.mkdir(parents=True)
        (web_dir / "index.html").write_text("<!doctype html><html><body>ok</body></html>", encoding="utf-8")
        data_dir = Path(tmp) / "data"
        services = Services.create(
            data_dir=str(data_dir), app_dir=str(app_dir),
            environ={"DEEPANALYZE_MCP_DATA_DIR": str(data_dir), "DEEPANALYZE_MCP_WORKER_MODULE": "mcp_service.tests.fake_worker"},
        )
        services.agent = FakeAgent()
        services.runs = RunManager(services)
        return services

    def test_admin_route_forwards_to_the_app_api(self):
        write = {"x-requested-with": "deepanalyze-mcp"}
        with tempfile.TemporaryDirectory() as tmp:
            services = self._services(tmp)
            agent = services.agent
            app = create_app(services, surface="all", web_dir=Path(tmp) / "release" / "web")
            with TestClient(app) as client:
                self.assertEqual(client.get("/admin/api/descriptions/stats").status_code, 401)
                self.assertEqual(client.post("/admin/api/descriptions/settings", json={}).status_code, 401)
                client.post("/admin/api/setup", json={"setup_token": services.admin.ensure_setup_token(), "password": "admin-password-1"})
                client.post("/admin/api/login", json={"password": "admin-password-1"})
                # 写操作仍要带防跨站请求头
                self.assertEqual(client.post("/admin/api/descriptions/settings", json={"enabled": False}).status_code, 403)

                self.assertEqual(client.get("/admin/api/descriptions/tables?q=%E8%88%B1%E5%8D%95&limit=5").status_code, 200)
                self.assertEqual(agent.requests[-1][:4], ("GET", "/tables", "q=%E8%88%B1%E5%8D%95&limit=5", None))
                client.patch("/admin/api/descriptions/tables/t-1", json={"name": "a", "caliber": "只算已结关"}, headers=write)
                self.assertEqual(agent.requests[-1][:4], ("PATCH", "/tables/t-1", "", {"name": "a", "caliber": "只算已结关"}))
                client.delete("/admin/api/descriptions/tables/t-1", headers=write)
                self.assertEqual(agent.requests[-1][:4], ("DELETE", "/tables/t-1", "", None))
                client.post("/admin/api/descriptions/tables/t-1/status", json={"status": "confirmed"}, headers=write)
                self.assertEqual(agent.requests[-1][:4], ("POST", "/tables/t-1/status", "", {"status": "confirmed"}))
                # 只转交应用接口支持的四种方法
                self.assertEqual(client.put("/admin/api/descriptions/tables", json={}, headers=write).status_code, 404)

                # 上传：文件名与内容原样交给应用（文件名里可以带目录和中文）
                response = client.post(
                    "/admin/api/descriptions/documents", headers=write,
                    files=[("files", ("C:\\资料\\报关说明.docx", b"PK\x03\x04docx", "application/octet-stream")),
                           ("files", ("说 明.txt", "文字".encode("utf-8"), "text/plain"))],
                )
                self.assertEqual(response.status_code, 200, response.text)
                method, path, _query, body, files = agent.requests[-1]
                self.assertEqual((method, path, body), ("POST", "/documents", None))
                self.assertEqual([(name, data) for name, data in files], [("报关说明.docx", b"PK\x03\x04docx"), ("说 明.txt", "文字".encode("utf-8"))])

                bad = client.post("/admin/api/descriptions/tables", content=b"{not json", headers={**write, "content-type": "application/json"})
                self.assertEqual(bad.status_code, 400)
                self.assertEqual(bad.json()["error"], "请求内容不是有效的 JSON。")

    def test_knowledge_search_tool_also_returns_descriptions(self):
        with tempfile.TemporaryDirectory() as tmp:
            services = self._services(tmp)
            app = create_app(services, surface="all", web_dir=Path(tmp) / "release" / "web")
            headers_json = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
            with TestClient(app) as client:
                client.post("/admin/api/setup", json={"setup_token": services.admin.ensure_setup_token(), "password": "admin-password-1"})
                client.post("/admin/api/login", json={"password": "admin-password-1"})
                token = client.post("/admin/api/tokens", json={"name": "t1"}, headers={"x-requested-with": "deepanalyze-mcp"}).json()["token"]
                auth = {**headers_json, "Authorization": f"Bearer {token}"}
                client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "unittest", "version": "1.0"}}}, headers=auth)

                def call(name, arguments):
                    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, headers=auth)
                    return json.loads(response.json()["result"]["content"][0]["text"])

                result = call("search_business_knowledge", {"query": "报关单", "limit": 5})
                self.assertEqual(result["hits"], [{"title": "命中:报关单"}])
                self.assertEqual(result["table_descriptions"], [{"type": "table_description", "table": "customs_declarations"}])
                self.assertNotIn("table_descriptions_error", result)
                # 表描述读不到时，知识库条目照常返回，并带上原因
                services.agent.description_search = mock.Mock(side_effect=RuntimeError("表描述库暂时打不开"))
                result = call("search_business_knowledge", {"query": "报关单"})
                self.assertEqual(result["hits"], [{"title": "命中:报关单"}])
                self.assertEqual(result["table_descriptions"], [])
                self.assertIn("表描述库暂时打不开", result["table_descriptions_error"])
