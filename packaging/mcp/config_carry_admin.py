"""演练用：“带入旧版配置”演练用的管理接口客户端（在容器里用随包解释器执行）。

    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> stats
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> search <检索词>
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> ingest <文件>
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> models
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> sources
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> model-test
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> source-test <数据库类型>
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> source-smoke <数据库类型>
    deepanalyze-mcp python /tools/config_carry_admin.py <服务根地址> <数据目录> mcp-sources

输出只有计数、命中的表名、接口给出的文字与连通测试的结果，不含任何密钥。
退出码 3 表示接口拒绝了这次请求（或连通测试没有通过）；source-smoke 沿用 MCP 自检的退出码。
"""

import asyncio
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, "/tools")
from package_e2e import HEADER, Admin  # noqa: E402

# Docker 演练里管理员口令由那边的脚本设定，用环境变量传进来。
PASSWORD = os.environ.get("CARRY_ADMIN_PASSWORD") or "e2e-knowledge-password"


def session(base: str, data_dir: str) -> Admin:
    admin = Admin(base)
    state = admin.call("GET", "/admin/api/state")
    if not state.get("configured"):
        token_file = Path(data_dir) / "service" / "setup.token"
        token = json.loads(token_file.read_text(encoding="utf-8")).get("token")
        admin.call("POST", "/admin/api/setup", {"setup_token": token, "password": PASSWORD})
    admin.call("POST", "/admin/api/login", {"password": PASSWORD})
    return admin


def summary(admin: Admin) -> str:
    stats = admin.call("GET", "/admin/api/knowledge")["stats"]
    return (
        f"documents={stats.get('documents')} ready={stats.get('ready_documents')} "
        f"failed={stats.get('failed_documents')} entries={stats.get('entries')} tables={stats.get('tables')}"
    )


def ingest(admin: Admin, path: str) -> int:
    content = Path(path).read_bytes()
    boundary = "----knowledge-carry-boundary"
    body = (
        f"--{boundary}\r\n".encode()
        + b'Content-Disposition: form-data; name="namespace"\r\n\r\npage\r\n'
        + f"--{boundary}\r\n".encode()
        + f'Content-Disposition: form-data; name="file"; filename="{Path(path).name}"\r\n'.encode("utf-8")
        + b"Content-Type: application/octet-stream\r\n\r\n"
        + content
        + f"\r\n--{boundary}--\r\n".encode()
    )
    request = urllib.request.Request(
        admin.base + "/admin/api/knowledge/ingest",
        data=body,
        method="POST",
        headers={**HEADER, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with admin.opener.open(request, timeout=120) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as error:
        print(f"已拒绝：{error.code} {error.read().decode('utf-8', 'replace')[:400]}")
        return 3
    print(f"status={result['result'].get('status')} | {summary(admin)}")
    return 0


def masked(value) -> bool:
    text = str(value or "")
    return not text or "__KEEP__" in text


def analysis_provider(config: dict) -> tuple[list, dict | None]:
    analysis = (config.get("roles") or {}).get("analysis") or {}
    providers = analysis.get("providers") or []
    selected = next((item for item in providers if item.get("id") == analysis.get("selected_id")), None)
    return providers, selected


def saved_sources(admin: Admin) -> list:
    return admin.call("GET", "/admin/api/sources")["connections"]


def source_of_type(sources: list, db_type: str) -> dict | None:
    return next((item for item in sources if str(item.get("dbType") or "") == db_type), None)


def models(admin: Admin) -> int:
    config = admin.call("GET", "/admin/api/models")["config"]
    providers, selected = analysis_provider(config)
    hidden = all(masked(item.get("apiKey")) for item in providers)
    print(
        f"analysis_providers={len(providers)} selected={'yes' if selected else 'no'} "
        f"masked={'yes' if hidden else 'no'} roles={','.join(sorted(config.get('roles') or {}))}"
    )
    return 0


def sources(admin: Admin) -> int:
    items = saved_sources(admin)
    kinds: dict[str, int] = {}
    for item in items:
        kinds[str(item.get("dbType") or "")] = kinds.get(str(item.get("dbType") or ""), 0) + 1
    hidden = all(masked(value) for item in items for key, value in (item.get("config") or {}).items() if key in ("password", "access_key"))
    listing = ",".join(f"{kind}:{count}" for kind, count in sorted(kinds.items()))
    print(f"sources={len(items)} types={listing} masked={'yes' if hidden else 'no'}")
    return 0


def model_test(admin: Admin) -> int:
    _, selected = analysis_provider(admin.call("GET", "/admin/api/models")["config"])
    if selected is None:
        print("没有已选用的分析模型")
        return 3
    result = admin.call("POST", "/admin/api/models/test", {"config": selected, "role": "analysis"}, timeout=150)
    print(f"success={'yes' if result.get('success') else 'no'} message: {str(result.get('message') or '')[:160]}")
    return 0 if result.get("success") else 3


def source_test(admin: Admin, db_type: str) -> int:
    source = source_of_type(saved_sources(admin), db_type)
    if source is None:
        print(f"没有 {db_type} 类型的已保存数据源")
        return 3
    result = admin.call(
        "POST", "/admin/api/sources/test",
        {"db_type": source["dbType"], "config": source["config"], "source_id": source["id"]}, timeout=180,
    )
    usable = bool(result.get("success")) and result.get("metadata_readable", True) and result.get("query_ok", True)
    print(
        f"success={'yes' if result.get('success') else 'no'} metadata_readable={result.get('metadata_readable', True)} "
        f"query_ok={result.get('query_ok', True)} message: {str(result.get('message') or '')[:160]}"
    )
    return 0 if usable else 3


def source_smoke(admin: Admin, db_type: str) -> int:
    """已保存（带入）的数据源经 MCP 协议：读表名、表结构，执行只读查询。令牌用完即撤销。"""
    source = source_of_type(saved_sources(admin), db_type)
    if source is None:
        print(f"没有 {db_type} 类型的已保存数据源")
        return 3
    created = admin.call("POST", "/admin/api/tokens", {"name": "演练：沿用旧配置"})
    try:
        from mcp_service.smoke import run_checks

        ok = asyncio.run(run_checks(f"{admin.base}/mcp", created["token"], source_id=source["id"], sql="SELECT 1 AS ok"))
    finally:
        admin.call("POST", f"/admin/api/tokens/{created['record']['id']}/revoke")
    return 0 if ok else 1


def mcp_sources(admin: Admin) -> int:
    """MCP 工具 list_data_sources 对已保存（带入）数据源的表述：只输出类型与表述用到的字段名，不输出连接目标。"""
    created = admin.call("POST", "/admin/api/tokens", {"name": "演练：沿用旧配置"})
    try:
        from mcp_service.smoke import _data, mcp_client

        async def listing() -> list:
            async with mcp_client(f"{admin.base}/mcp", created["token"]) as client:
                return _data(await client.call_tool("list_data_sources", {}), "list_data_sources").get("sources") or []

        sources = asyncio.run(listing())
    finally:
        admin.call("POST", f"/admin/api/tokens/{created['record']['id']}/revoke")
    kinds: dict[str, int] = {}
    for item in sources:
        kinds[str(item.get("db_type") or "")] = kinds.get(str(item.get("db_type") or ""), 0) + 1
    odps = [item for item in sources if str(item.get("db_type") or "") in ("maxcompute", "odps", "mc")]
    described = "none"
    if odps:
        own_words = all("endpoint" in item and "project" in item and "host" not in item and "database" not in item for item in odps)
        described = "endpoint+project" if own_words else "other"
    listing = ",".join(f"{kind}:{count}" for kind, count in sorted(kinds.items()))
    print(f"mcp_sources={len(sources)} types={listing} maxcompute_described_by={described}")
    return 0


def main() -> int:
    base, data_dir, command = sys.argv[1], sys.argv[2], sys.argv[3]
    admin = session(base, data_dir)
    if command == "stats":
        print(summary(admin))
    elif command == "search":
        query = urllib.parse.quote(sys.argv[4])
        hits = admin.call("GET", f"/admin/api/knowledge/search?q={query}&limit=5")["hits"]
        print(f"hits={len(hits)}")
        print("tables=" + ",".join(sorted({str(hit.get("table_name") or "") for hit in hits})))
    elif command == "ingest":
        return ingest(admin, sys.argv[4])
    elif command == "models":
        return models(admin)
    elif command == "sources":
        return sources(admin)
    elif command == "model-test":
        return model_test(admin)
    elif command == "source-test":
        return source_test(admin, sys.argv[4])
    elif command == "source-smoke":
        return source_smoke(admin, sys.argv[4])
    elif command == "mcp-sources":
        return mcp_sources(admin)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        text = str(error)
        marker = "返回 400："
        if marker in text:
            # 接口按请求错误处理了这次请求（例如知识库目录服务账户读写不了）：后面是页面会显示的文字。
            print("已拒绝：" + text.split(marker, 1)[1][:400])
            sys.exit(3)
        print(f"ERROR {error.__class__.__name__}: {text[:400]}")
        sys.exit(1)
