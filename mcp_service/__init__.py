"""DeepAnalyze MCP 服务：把现有数据分析智能体以 MCP 协议对外提供。

本包不修改 ``demo/chat`` 下的应用代码，只调用其中已有的函数。
"""
from __future__ import annotations

from pathlib import Path

SERVICE_NAME = "deepanalyze-mcp"
# 安装包修订号：应用版本（根目录 VERSION）不变而 MCP 服务自身有变更时递增。
# mcp.3：修复管理页“业务知识 → 上传导入单文件”报 500（桥接层缺少导入方法），失败改为如实提示。
# mcp.4：安装包与镜像不再携带 API/workspace 下的本机运行数据；数据源的字段名与应用（网页版“数据库设置”）
#         统一，两边共用同一份已保存的连接；管理页的“结果读取方式”改为真正生效，并补上 Logview Host 与连接属性。
# mcp.5：报告里的图片按相对路径、本机绝对路径或旧版本本机地址引用时，管理页显示不出来、经 MCP 取结果也不内嵌，
#         现在读取时统一改写为 /workspace-files/…（只改写本次会话内确实存在的文件）；文件名里带“%加两位十六进制”
#         的文件不再被重复解码而取不到。
# mcp.6：一次分析产出多个 .md 时，“正式报告”按应用的收尾规则取与本轮最新 PDF 同名的 Markdown，
#         不再取按文件名排序的第一个（那常常是中途另存的结果表）。
# mcp.7：应用新增“表目录”（两万张表先按字段名初判候选表，再核对、再分析），随包带上；
#         管理页浏览表名每页 50/200/500 可选（默认 200），关键字同时找表名和字段名；
#         query_data 默认返回 1000 行、上限可配置（默认 2 万），离线知识检索单次上限 200。
# mcp.8：应用新增“表业务描述”（上传 Word/Excel/文本等资料，由解析模型整理成每张表的粒度、口径、注意事项与
#         字段释义，人工确认后在分析时作为关键指导注入）；管理页“业务知识”里可以上传、粘贴、整理、确认、
#         关联物理表；search_business_knowledge 的结果同时带出相关的表描述。
MCP_REVISION = 8
UNKNOWN_VERSION = "unknown"


def app_version() -> str:
    """Release or checkout root ``VERSION``; ``unknown`` outside such a layout."""
    try:
        return (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip() or UNKNOWN_VERSION
    except OSError:
        return UNKNOWN_VERSION


def package_version() -> str:
    version = app_version()
    return UNKNOWN_VERSION if version == UNKNOWN_VERSION else f"{version}+mcp.{MCP_REVISION}"
