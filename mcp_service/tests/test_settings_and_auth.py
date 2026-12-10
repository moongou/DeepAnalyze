"""配置优先级、外部地址推导、管理员鉴权与访问令牌单元测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mcp_service.admin_auth import AdminAuth, AdminAuthError, LoginThrottled
from mcp_service.settings import SettingsError, SettingsStore, external_base_url
from mcp_service.tokens import TokenStore, TokenStoreError


class SettingsTests(unittest.TestCase):
    def test_precedence_defaults_file_env_and_restart_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(tmp, environ={"DEEPANALYZE_MCP_LOG_LEVEL": "DEBUG"})
            running = store.initialize()
            self.assertEqual(running.port, 8300)
            self.assertEqual(running.log_level, "DEBUG")
            self.assertEqual(store.env_locked(), ("log_level",))

            effective, changed = store.update({"port": 9400, "max_concurrent_runs": 4, "public_base_url": "https://a.intra:8443/da/"})
            self.assertEqual(effective.port, 9400)
            self.assertEqual(effective.max_concurrent_runs, 4)
            self.assertEqual(effective.public_base_url, "https://a.intra:8443/da")
            self.assertIn("port", changed)
            # port 需重启生效，max_concurrent_runs 即时生效
            self.assertEqual(store.restart_pending(), ("port",))

            with self.assertRaises(SettingsError):
                store.update({"port": 70000})
            with self.assertRaises(SettingsError):
                store.update({"admin_port": 9400})  # 与 port 相同

    def test_external_base_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(tmp, environ={})
            s = store.initialize()
            self.assertEqual(
                external_base_url({"host": "10.0.0.5:8300"}, s),
                "http://10.0.0.5:8300",
            )
            self.assertEqual(
                external_base_url(
                    {
                        "x-forwarded-proto": "https",
                        "x-forwarded-host": "cloud.intra:8443",
                        "x-forwarded-prefix": "/mcp-gw/",
                    },
                    s,
                ),
                "https://cloud.intra:8443/mcp-gw",
            )
            s2, _ = store.update({"public_base_url": "https://fixed.intra:9000/app"})
            self.assertEqual(external_base_url({"host": "127.0.0.1:8300"}, s2), "https://fixed.intra:9000/app")

    def test_container_image_environment(self):
        """镜像用环境变量固定容器内端口：设置文件里的端口不再生效，页面请求改端口被拒绝。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(
                tmp,
                environ={
                    "DEEPANALYZE_MCP_CONTAINER": "1",
                    "DEEPANALYZE_MCP_HOST": "0.0.0.0",
                    "DEEPANALYZE_MCP_PORT": "9000",
                },
            )
            service_dir = Path(tmp) / "service"
            service_dir.mkdir()
            with open(service_dir / "settings.json", "w", encoding="utf-8") as handle:
                handle.write('{"port": 8300, "max_concurrent_runs": 3}')
            running = store.initialize()
            self.assertEqual(running.port, 9000)
            self.assertEqual(running.max_concurrent_runs, 3)

            state = store.public_state()
            self.assertTrue(state["container"])
            self.assertEqual(state["values"]["port"], 9000)
            self.assertIn("port", state["env_locked"])

            with self.assertRaises(SettingsError):
                store.update({"port": 9400})
            # 未被环境变量接管的项照常可改，重启后是否生效仍按原规则判断
            effective, _ = store.update({"public_base_url": "https://mcp.intra"})
            self.assertEqual(effective.port, 9000)
            self.assertEqual(effective.public_base_url, "https://mcp.intra")

            self.assertFalse(SettingsStore(tmp, environ={}).container_mode())


class AdminAuthTests(unittest.TestCase):
    def test_setup_login_change_password_and_throttle(self):
        now = [1000.0]
        with tempfile.TemporaryDirectory() as tmp:
            auth = AdminAuth(Path(tmp), clock=lambda: now[0])
            self.assertFalse(auth.is_configured())
            setup_token = auth.ensure_setup_token()
            self.assertTrue((Path(tmp) / "setup.token").is_file())

            with self.assertRaises(AdminAuthError):
                auth.complete_setup("wrong-token", "password123")
            with self.assertRaises(AdminAuthError):
                auth.complete_setup(setup_token, "short")

            auth.complete_setup(setup_token, "strong-pass-123")
            self.assertTrue(auth.is_configured())
            self.assertFalse((Path(tmp) / "setup.token").exists())

            session = auth.login("strong-pass-123", "10.0.0.1")
            self.assertTrue(auth.verify_session(session))

            # 改密码使旧会话失效
            auth.change_password("strong-pass-123", "new-strong-pass-456")
            self.assertFalse(auth.verify_session(session))
            self.assertTrue(auth.verify_password("new-strong-pass-456"))

            # 错误密码触发限流
            for _ in range(10):
                with self.assertRaises(AdminAuthError):
                    auth.login("wrong-pass", "10.0.0.9")
            with self.assertRaises(LoginThrottled):
                auth.login("new-strong-pass-456", "10.0.0.9")


class TokenStoreTests(unittest.TestCase):
    def test_create_verify_expire_revoke_delete(self):
        now = [2000.0]
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.json", clock=lambda: now[0])
            created = store.create("client-a", expires_at=2100.0)
            raw = created["token"]
            rec_id = created["record"]["id"]
            self.assertTrue(raw.startswith("dam_"))

            verified = store.verify(raw)
            self.assertIsNotNone(verified)
            self.assertEqual(verified["id"], rec_id)
            self.assertIsNone(store.verify(raw + "x"))

            # 过期失效
            now[0] = 2200.0
            self.assertIsNone(store.verify(raw))

            # 永久令牌可撤销并删除
            c2 = store.create("client-b")
            self.assertIsNotNone(store.verify(c2["token"]))
            store.revoke(c2["record"]["id"])
            self.assertIsNone(store.verify(c2["token"]))
            store.delete(c2["record"]["id"])
            self.assertEqual(len(store.list()), 1)

            with self.assertRaises(TokenStoreError):
                store.create("past", expires_at=now[0] - 10)


if __name__ == "__main__":
    unittest.main()
