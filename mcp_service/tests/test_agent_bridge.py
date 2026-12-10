"""桥接层保存数据源的约定：空标识表示新建，占位符保留已存密钥；业务知识导入走应用自己的导入器。"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from mcp_service.agent_bridge import AgentBridge, SECRET_PLACEHOLDER

# 业务知识库是应用自带的模块；桥接层在运行时把应用目录加进模块搜索路径，测试里直接指定仓库中的应用目录。
APP_DIR = Path(__file__).resolve().parents[2] / "demo" / "chat"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import database_connection_store as connection_store  # noqa: E402


class FakeStore:
    """应用后端保存数据源的最小行为：标识缺失时生成，空白标识被拒绝。"""

    def __init__(self) -> None:
        self.connections: list[dict] = []
        self.received: list[dict] = []

    def get_user_db_configs(self, username):
        return {"connections": copy.deepcopy(self.connections)}

    def save_user_db_config(self, payload):
        self.received.append(copy.deepcopy(payload))
        connection = copy.deepcopy(payload["connection"])
        identifier = connection.get("id")
        if identifier is not None and (not isinstance(identifier, str) or not identifier.strip()):
            raise ValueError("数据库连接标识无效。")
        connection["id"] = identifier if identifier is not None else "db_generated"
        self.connections = [item for item in self.connections if item["id"] != connection["id"]] + [connection]
        return {"ok": True}


class DataSourceSaveTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.bridge = AgentBridge(self.store, SimpleNamespace(settings=SimpleNamespace(owner="mcp")))

    def test_blank_id_means_a_new_source(self):
        for blank in ("", "   "):
            with self.subTest(identifier=blank):
                self.bridge.save_data_source({"id": blank, "label": "新库", "dbType": "postgresql", "config": {"host": "db"}})
                sent = self.store.received[-1]["connection"]
                self.assertNotIn("id", sent, "空标识不应传给应用的存储")
                self.assertEqual(self.store.connections[-1]["id"], "db_generated")

    def test_existing_source_keeps_its_id_and_secret(self):
        self.bridge.save_data_source({"id": "", "dbType": "postgresql", "config": {"host": "db", "password": "stored-secret"}})
        source_id = self.store.connections[-1]["id"]
        self.bridge.save_data_source({
            "id": source_id, "dbType": "postgresql", "config": {"host": "new-host", "password": SECRET_PLACEHOLDER},
        })
        self.assertEqual(len(self.store.connections), 1)
        self.assertEqual(self.store.connections[0]["id"], source_id)
        self.assertEqual(self.store.connections[0]["config"], {"host": "new-host", "password": "stored-secret"})


class DataSourceFieldNamesTests(unittest.TestCase):
    """两边共用同一份已保存的连接：管理页保存与读出的字段名必须与应用（网页版）的一致。

    数据源的两个接口走应用真实的存储层，这里只把账户目录指到临时位置。
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root_for = lambda owner: Path(tmp.name) / "configs" / owner
        backend = SimpleNamespace(get_user_db_configs=self._get_user_db_configs, save_user_db_config=self._save_user_db_config)
        self.bridge = AgentBridge(backend, SimpleNamespace(settings=SimpleNamespace(owner="mcp")))

    def _get_user_db_configs(self, username):
        return {"success": True, "connections": connection_store.read_config(self.root_for, username)["connections"]}

    def _save_user_db_config(self, payload):
        saved = connection_store.update_connection(
            payload["username"], payload["connection"],
            lambda owner, filename, default: connection_store.read_config(self.root_for, owner, filename, default),
            lambda owner, filename, data: connection_store.write_config(self.root_for, owner, filename, data),
        )
        return {"success": True, **saved}

    def on_disk(self):
        return json.loads((self.root_for("mcp") / connection_store.FILENAME).read_text(encoding="utf-8"))["connections"]

    def test_sources_saved_by_an_earlier_console_are_read_under_the_application_field_names(self):
        # mcp.1–mcp.3 的管理页保存的写法：另一套字段名，读取方式写在不被应用读取的 prefer_tunnel 里
        earlier = {"id": "odps-a", "dbType": "maxcompute", "label": "生产 ODPS", "config": {
            "endpoint": "http://service.odps.inc/api", "project": "dw", "access_id": "ak-id",
            "access_key": "ak-secret", "tunnel_endpoint": "http://dt.odps.inc", "prefer_tunnel": "false"}}
        # 旧版本存储写下的文件：直接落盘，不经现在的存储层
        path = self.root_for("mcp") / connection_store.FILENAME
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"connections": [earlier]}, ensure_ascii=False), encoding="utf-8")
        raw = path.read_bytes()
        masked = self.bridge.data_sources()[0]["config"]
        self.assertEqual(masked, {
            "host": "http://service.odps.inc/api", "database": "dw", "user": "ak-id", "password": SECRET_PLACEHOLDER,
            "tunnel_endpoint": "http://dt.odps.inc", "use_instance_tunnel": False})
        self.assertEqual(self.bridge.data_sources(mask=False)[0]["config"]["password"], "ak-secret")
        self.assertEqual(path.read_bytes(), raw, "只读取时不改写文件")

    def test_saving_from_the_page_stores_the_application_field_names_and_keeps_the_secret(self):
        # 页面新建时不带标识，由应用的存储生成
        self.bridge.save_data_source({"dbType": "maxcompute", "label": "生产 ODPS", "config": {
            "host": "http://service.odps.inc/api", "database": "dw", "user": "ak-id", "password": "ak-secret"}})
        source_id = self.bridge.data_sources()[0]["id"]
        self.bridge.save_data_source({
            "id": source_id, "dbType": "maxcompute", "label": "生产 ODPS", "config": {
                "host": "http://new.odps.inc/api", "database": "dw", "user": "ak-id",
                "password": SECRET_PLACEHOLDER, "use_instance_tunnel": "false"}})
        self.assertEqual(self.on_disk(), [{"id": source_id, "dbType": "maxcompute", "label": "生产 ODPS", "config": {
            "host": "http://new.odps.inc/api", "database": "dw", "user": "ak-id", "password": "ak-secret",
            "use_instance_tunnel": "false"}}])


class DataSourceSummaryTests(unittest.TestCase):
    """list_data_sources 交给模型的内容：按数据库类型表述连接目标，不含任何凭据。"""

    def test_maxcompute_is_described_as_endpoint_and_project(self):
        from mcp_service.data_tools import source_summary
        base = {"id": "odps-a", "label": "生产 ODPS", "dbType": "maxcompute"}
        stored = {"host": "http://service.odps.inc/api", "database": "dw", "user": "ak-id", "password": "ak-secret",
                  "schema": "sales", "tunnel_endpoint": "http://dt.odps.inc", "use_instance_tunnel": False, "quota_name": "q"}
        summary = source_summary({**base, "config": stored})
        self.assertEqual(summary, {"id": "odps-a", "label": "生产 ODPS", "db_type": "maxcompute", "endpoint": "http://service.odps.inc/api",
                                   "project": "dw", "schema": "sales", "tunnel_endpoint": "http://dt.odps.inc"})
        earlier = {"endpoint": "http://service.odps.inc/api", "project": "dw", "access_id": "ak-id", "access_key": "ak-secret"}
        self.assertEqual(source_summary({**base, "dbType": "odps", "config": earlier}),
                         {"id": "odps-a", "label": "生产 ODPS", "db_type": "odps", "endpoint": "http://service.odps.inc/api", "project": "dw"})

    def test_relational_sources_keep_host_port_and_database(self):
        from mcp_service.data_tools import source_summary
        summary = source_summary({"id": "pg", "label": "报关库", "dbType": "postgresql",
                                  "config": {"host": "10.0.0.5", "port": "5432", "database": "cus", "user": "reader", "password": "pg-secret"}})
        self.assertEqual(summary, {"id": "pg", "label": "报关库", "db_type": "postgresql", "host": "10.0.0.5", "port": "5432", "database": "cus"})
        for value in summary.values():
            self.assertNotIn("secret", str(value))


class KnowledgeIngestTests(unittest.TestCase):
    """管理页的单文件导入：进账户自己的知识库、可检索、重复上传不重复入库、失败作为结果返回。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        backend = SimpleNamespace(_get_user_config_dir=lambda owner: root / "configs" / owner)
        self.bridge = AgentBridge(backend, SimpleNamespace(settings=SimpleNamespace(owner="mcp")))
        self.dictionary = root / "dictionary.csv"
        self.write_dictionary("ALPHA,CODE,CHAR(3),001,0")

    def write_dictionary(self, row: str) -> None:
        self.dictionary.write_text(f"表名,字段名,数据类型,代码枚举,精度\n{row}\n", encoding="utf-8-sig")

    def tables(self, query: str) -> set[str]:
        return {hit["table_name"] for hit in self.bridge.knowledge_search(query, limit=10)}

    def test_upload_is_stored_searchable_and_not_duplicated(self):
        first = self.bridge.ingest_knowledge(self.dictionary, "demo")
        self.assertEqual(first["status"], "imported")
        self.assertEqual(first["entry_count"], 1)
        self.assertEqual((first["source_path"], first["namespace"]), ("dictionary.csv", "demo"))
        json.dumps(first)

        stats = self.bridge.knowledge_stats()
        self.assertEqual((stats["documents"], stats["ready_documents"], stats["entries"]), (1, 1, 1))
        self.assertEqual(Path(stats["root"]), Path(self.bridge.knowledge_store().root))
        self.assertEqual(self.tables("ALPHA"), {"ALPHA"})

        again = self.bridge.ingest_knowledge(self.dictionary, "demo")
        self.assertEqual(again["status"], "unchanged")
        self.assertEqual(self.bridge.knowledge_stats()["documents"], 1)

    def test_changed_content_replaces_the_previous_entries_of_the_same_file(self):
        self.bridge.ingest_knowledge(self.dictionary, "demo")
        self.write_dictionary("BRAVO,AMT,DECIMAL(18,2),,2")
        updated = self.bridge.ingest_knowledge(self.dictionary, "demo")
        self.assertEqual(updated["status"], "updated")
        stats = self.bridge.knowledge_stats()
        self.assertEqual((stats["documents"], stats["entries"]), (1, 1))
        # 检索按词做 OR 匹配：两个表名不能有共同的词，否则“旧表已不在”的断言没有意义。
        self.assertEqual(self.tables("BRAVO"), {"BRAVO"})
        self.assertEqual(self.tables("ALPHA"), set())

    def test_same_file_in_another_namespace_is_a_separate_document(self):
        self.bridge.ingest_knowledge(self.dictionary, "demo")
        self.assertEqual(self.bridge.ingest_knowledge(self.dictionary, "rules")["status"], "imported")
        self.assertEqual(self.bridge.knowledge_stats()["documents"], 2)

    def test_unreadable_file_is_a_failed_result_not_an_exception(self):
        broken = self.dictionary.parent / "broken.xlsx"
        broken.write_bytes(b"not a workbook")
        result = self.bridge.ingest_knowledge(broken, "demo")
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["error"])
        stats = self.bridge.knowledge_stats()
        self.assertEqual((stats["documents"], stats["ready_documents"], stats["failed_documents"]), (1, 0, 1))

    def test_upload_limit_and_success_statuses_match_the_application(self):
        from business_knowledge.cli import IMPORT_STATUSES
        from business_knowledge.models import MAX_FILE_BYTES

        from mcp_service.admin_config_api import IMPORT_OK_STATUSES, MAX_UPLOAD_BYTES

        self.assertEqual(MAX_UPLOAD_BYTES, MAX_FILE_BYTES)
        self.assertEqual(set(IMPORT_STATUSES) - IMPORT_OK_STATUSES, {"failed", "needs_conversion"})


if __name__ == "__main__":
    unittest.main()
