"""安装包内容的底线：被 git 忽略的本机数据不进包；进了包，体检必须不通过。

2026-12-10 发现 mcp.1–mcp.3 的安装包与镜像带着 API/workspace 下 45 个本机文件（独立 API 服务留下的
账户库、审计库与生成的报告，都在 .gitignore 里），而当时的体检没有对应规则。
"""
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "packaging" / "mcp", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import stage  # noqa: E402
import verify_package  # noqa: E402


class StagingTests(unittest.TestCase):
    def test_the_api_workspace_is_never_staged(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "API", Path(tmp) / "staged"
            (source / "workspace" / "_exports").mkdir(parents=True)
            (source / "tests").mkdir()
            (source / "main.py").write_text("x = 1\n", encoding="utf-8")
            (source / "workspace" / "_deepanalyze.db").write_bytes(b"local accounts")
            (source / "workspace" / "_exports" / "report.md").write_text("local report\n", encoding="utf-8")
            (source / "tests" / "test_main.py").write_text("x = 1\n", encoding="utf-8")
            stage._copy_tree(source, target, top_dirs=frozenset(stage.API_TOP_LEVEL_EXCLUDED_DIRS),
                             top_files=stage.TOP_LEVEL_EXCLUDED_FILES)
            self.assertEqual(sorted(str(item.relative_to(target)) for item in target.rglob("*")), ["main.py"])


class IgnoredSourcePathsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "packaging@example.invalid")
        self.git("config", "user.name", "packaging test")
        (self.root / ".gitignore").write_text("**/workspace/\n", encoding="utf-8")
        (self.root / "API" / "workspace").mkdir(parents=True)
        (self.root / "API" / "main.py").write_text("x = 1\n", encoding="utf-8")
        (self.root / "API" / "workspace" / "_deepanalyze.db").write_bytes(b"local accounts")
        (self.root / "demo" / "chat").mkdir(parents=True)
        (self.root / "demo" / "chat" / "backend.py").write_text("x = 1\n", encoding="utf-8")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def test_ignored_files_are_listed_by_their_path_inside_the_package(self):
        self.git("add", ".")
        self.git("commit", "-qm", "init")
        self.assertEqual(verify_package.load_ignored_source_paths(self.root), {"release/API/workspace/_deepanalyze.db"})

    def test_files_that_are_new_but_not_ignored_are_not_listed(self):
        self.git("add", ".")
        self.git("commit", "-qm", "init")
        (self.root / "mcp_service" / "new_module.py").parent.mkdir()
        (self.root / "mcp_service" / "new_module.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(verify_package.load_ignored_source_paths(self.root), {"release/API/workspace/_deepanalyze.db"})

    def test_without_a_git_checkout_the_check_is_skipped_rather_than_passed_silently(self):
        with tempfile.TemporaryDirectory() as plain:
            self.assertIsNone(verify_package.load_ignored_source_paths(Path(plain)))


class ArchiveCheckTests(unittest.TestCase):
    def archive(self, names: list[str]) -> Path:
        """A minimal package archive holding the given files; only the content rules matter here."""
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        path = directory / "sample.tar.gz"
        with tarfile.open(path, "w:gz") as tar:
            for name in names:
                member = tarfile.TarInfo(f"sample/{name}")
                member.size = 4
                tar.addfile(member, io.BytesIO(b"test"))
        return path

    def test_the_api_workspace_in_an_archive_is_rejected_without_git(self):
        report = verify_package.verify_tar(self.archive(["release/API/workspace/_deepanalyze.db"]), [], None)
        self.assertFalse(report["ok"])
        self.assertIn("不应随包分发的账号数据或开发文件：release/API/workspace/_deepanalyze.db", report["problems"])

    def test_any_file_whose_source_is_ignored_is_rejected(self):
        def content_problems(ignored: set[str]) -> list[str]:
            # 这个最小归档没有清单，完整性方面的提示在所难免；这里只看内容规则
            return [item for item in verify_package.verify_tar(path, [], ignored)["problems"] if item.startswith(("来源文件被", "不应随包分发"))]

        path = self.archive(["release/API/notes/local.json", "release/API/main.py"])
        self.assertEqual(content_problems({"release/API/notes/local.json"}),
                         ["来源文件被 git 忽略，属于本机数据，不应随包分发：release/API/notes/local.json"])
        self.assertEqual(content_problems(set()), [])


if __name__ == "__main__":
    unittest.main()
