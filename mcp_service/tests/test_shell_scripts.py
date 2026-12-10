"""安装脚本与管理脚本的静态检查（随包分发的 shell 必须在 bash 3.2 与 bash 5 下都可运行）。"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = sorted(
    list((ROOT / "packaging" / "mcp").glob("*.sh"))
    + list((ROOT / "packaging" / "mcp" / "templates").glob("*.sh"))
    + list((ROOT / "mcp_service").glob("*.sh"))
)
# bash 3.2（macOS 自带）在 UTF-8 环境下会把紧跟变量名的多字节字符当成变量名的一部分：
# "$DIR，" 取到的是一个不存在的变量。紧跟中文的变量必须写成 ${DIR}。
UNBRACED_BEFORE_NON_ASCII = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)(?=[^\x00-\x7f])")


class ShellScriptTests(unittest.TestCase):
    def test_scripts_are_found(self):
        self.assertIn(ROOT / "packaging" / "mcp" / "templates" / "install.sh", SCRIPTS)
        self.assertGreaterEqual(len(SCRIPTS), 6)

    def test_variables_next_to_non_ascii_text_are_braced(self):
        for script in SCRIPTS:
            for number, line in enumerate(script.read_text(encoding="utf-8").splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                match = UNBRACED_BEFORE_NON_ASCII.search(line)
                self.assertIsNone(match, f"{script.name}:{number}: ${match and match.group(1)} 后面紧接中文字符，应写成 ${{{match and match.group(1)}}}")

    def test_scripts_parse_under_the_local_bash(self):
        for script in SCRIPTS:
            result = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{script.name}: {result.stderr}")


if __name__ == "__main__":
    unittest.main()
