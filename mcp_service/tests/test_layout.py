"""数据目录软链接布局单元测试。"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from mcp_service import cli
from mcp_service.layout import DATA_LINKS, ensure_data_links, link_problems, remove_data_links


class LayoutTests(unittest.TestCase):
    def test_ensure_verify_relink_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = root / "release"
            (release / "demo" / "chat").mkdir(parents=True)
            data1 = root / "data1"
            data2 = root / "data2"

            # 初始缺少链接
            self.assertTrue(link_problems(release, data1))

            changed = ensure_data_links(release, data1)
            self.assertEqual(len(changed), len(DATA_LINKS))
            self.assertEqual(link_problems(release, data1), [])

            # 指向另一个数据目录应报告不匹配
            self.assertTrue(link_problems(release, data2))
            ensure_data_links(release, data2, relink=True)
            self.assertEqual(link_problems(release, data2), [])

            remove_data_links(release)
            self.assertTrue(link_problems(release, data2))

    def test_relative_links_survive_moving_the_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            release = root / "releases" / "1.0"
            (release / "demo" / "chat").mkdir(parents=True)
            data = root / "data"

            ensure_data_links(release, data, relative=True)
            link = release / "demo" / "chat" / "configs"
            self.assertFalse(os.readlink(link).startswith("/"))
            self.assertEqual(link_problems(release, data), [])

            # 非 root 安装的整体搬迁：版本目录与数据目录的相对位置不变，链接应继续有效。
            moved = root / "moved"
            moved.mkdir()
            shutil.move(str(root / "releases"), str(moved / "releases"))
            shutil.move(str(data), str(moved / "data"))
            self.assertEqual(link_problems(moved / "releases" / "1.0", moved / "data"), [])

            # 指向别的目录的相对链接必须被识别出来。
            (moved / "elsewhere").mkdir()
            self.assertTrue(link_problems(moved / "releases" / "1.0", moved / "elsewhere"))

    def test_relink_command_accepts_explicit_app_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            app_dir = root / "app" / "demo" / "chat"
            app_dir.mkdir(parents=True)
            code = cli.main(["relink", "--data-dir", str(root / "data"), "--app-dir", str(app_dir), "--relative"])
            self.assertEqual(code, 0)
            self.assertEqual(link_problems(root / "app", root / "data"), [])


if __name__ == "__main__":
    unittest.main()
