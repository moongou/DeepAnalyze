"""测试用的分析子进程：按问题里的关键字输出确定的事件流，不访问模型或数据库。

用法：设置 DEEPANALYZE_MCP_WORKER_MODULE=mcp_service.tests.fake_worker。
关键字：``slow`` 长时间运行（用于取消与超时）；``fail`` 报错退出；``crash`` 无事件直接退出；
``chatty`` 额外输出大量很小的增量；其余情况产出一份报告与一张图片并正常结束。
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

# 1x1 的 PNG。
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def main() -> None:
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    events = sys.stdout
    sys.stdout = sys.stderr

    def emit(kind: str, **payload) -> None:
        events.write(json.dumps({"type": kind, "ts": time.time(), **payload}, ensure_ascii=False) + "\n")
        events.flush()

    question = str(spec.get("question") or "")
    session_dir = Path(os.environ["DEEPANALYZE_MCP_DATA_DIR"]) / "workspace" / spec["owner"] / spec["session_id"] / "generated"
    session_dir.mkdir(parents=True, exist_ok=True)
    emit("start", session_id=spec["session_id"])
    if "crash" in question:
        os._exit(3)
    if "fail" in question:
        emit("error", message="模拟的分析失败")
        os._exit(1)
    for tag, body in (("Analyze", "理解问题"), ("TaskTree", "拆解任务"), ("Code", "print('ok')"), ("Execute", "[SQL OK] rows=3")):
        emit("delta", text=f"<{tag}>{body}</{tag}>\n")
        time.sleep(0.05)
    if "slow" in question:
        for index in range(600):
            emit("delta", text=f"步骤 {index}\n")
            time.sleep(0.1)
    if "chatty" in question:
        # 大量很小的增量：用于验证事件读取的合并与分页。
        for index in range(300):
            emit("delta", text=f"片段{index}；")
    report = session_dir / "测试报告.md"
    image = session_dir / "chart.png"
    image.write_bytes(PNG)
    # 应用调用技能时生成的无后缀辅助脚本：不是交付物，不应出现在产物清单里。
    (session_dir / "markdown2pdf").write_text("#!/usr/bin/env python\n", encoding="utf-8")
    report.write_text(f"# 测试报告\n\n问题：{question}\n\n![图表](/workspace-files/{spec['owner']}/{spec['session_id']}/generated/chart.png)\n", encoding="utf-8")
    answer = f"这是对“{question}”的模拟结论。"
    if "relative" in question:
        # 应用写报告时会用相对会话目录、相对报告所在目录、执行代码时拿到的本机绝对路径引用同一张图，
        # 也会写出不合 Markdown 语法的含空格地址：读取时要统一成 /workspace-files/…。
        (session_dir / "趋势 图.png").write_bytes(PNG)
        # 文件名里的“%20”是文件名的一部分，不是地址编码。
        (session_dir / "增长50%2024.csv").write_text("口径,数值\n", encoding="utf-8")
        report.write_text(
            "# 测试报告\n\n"
            "![相对会话目录](generated/chart.png)\n"
            "![相对报告目录](./chart.png)\n"
            f"![本机绝对路径]({image.as_posix()})\n"
            "![带标题](chart.png \"标题\")\n"
            "![含空格](<趋势 图.png>)\n"
            "![未加尖括号](趋势 图.png)\n"
            "```md\n![代码块示例](chart.png)\n```\n",
            encoding="utf-8",
        )
        answer += "![图](generated/chart.png)"
    if "twomd" in question:
        # 分析中途另存的结果表也用 .md 扩展名，文件名按字母序排在正式报告前面。
        report.unlink()
        (session_dir / "a_result_table.md").write_text("企业,报关单数量\n甲,1\n", encoding="utf-8")
        if "plain" in question:
            # 文件名里没有“报告”字样：取最大的一个。
            (session_dir / "notes.md").write_text("# 说明\n" + "正文。" * 50 + "\n", encoding="utf-8")
            (session_dir / "z_table.md").write_text("a,b\n1,2\n", encoding="utf-8")
        elif "nopdf" in question:
            # 没有 PDF：取文件名含“报告”的，哪怕它更小。
            (session_dir / "结果报告.md").write_text("# 结果报告\n\n正文。\n", encoding="utf-8")
            (session_dir / "附表数据.md").write_text("a,b\n" + "1,2\n" * 40, encoding="utf-8")
        else:
            # 有 PDF：取与本轮最新 PDF 同名的 Markdown。
            (session_dir / "分析报告.md").write_text("# 分析报告\n\n正文。\n", encoding="utf-8")
            (session_dir / "分析报告.pdf").write_bytes(b"%PDF-1.4 fake")
    base = f"/workspace-files/{spec['owner']}/{spec['session_id']}/generated"
    emit("delta", text=f"<File>\n- [测试报告.md]({base}/测试报告.md)\n![chart.png]({base}/chart.png)\n- [markdown2pdf]({base}/markdown2pdf)\n</File>\n")
    emit("delta", text=f"<Answer>{answer}</Answer>")
    emit("done")
    os._exit(0)


if __name__ == "__main__":
    main()
