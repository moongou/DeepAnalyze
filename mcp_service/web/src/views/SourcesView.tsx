import { useEffect, useState } from "react";
import { Database, Eye, Plus, RefreshCw, Search, Trash2, Zap } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import { READ_MODES, newConfig, readModeOf, targetSummary, textOf, withReadMode, type ReadMode, type SourceConfig } from "../lib/sources";
import type { SourceConnection, TableDetail, TablePage, TestResult } from "../lib/types";
import { Badge, Button, Card, EmptyState, Field, Input, Notice, PageHeader, Select, Textarea } from "../components/ui";

const DB_TYPES = [
  { value: "maxcompute", label: "阿里云 MaxCompute (ODPS)" },
  { value: "postgresql", label: "PostgreSQL" },
  { value: "mysql", label: "MySQL / MariaDB" },
  { value: "oracle", label: "Oracle" },
  { value: "sqlserver", label: "SQL Server" },
  { value: "dm", label: "达梦 DM" },
  { value: "kingbase", label: "人大金仓 Kingbase" },
  { value: "gaussdb", label: "GaussDB / openGauss" },
];

function newSource(dbType = "maxcompute"): SourceConnection {
  return { id: "", label: "", dbType, config: newConfig(dbType) };
}

function testSucceeded(result: TestResult): boolean {
  if (!result.success) return false;
  if ("metadata_readable" in result && result.metadata_readable === false) return false;
  if ("query_ok" in result && result.query_ok === false) return false;
  return true;
}

export function SourcesView() {
  const [sources, setSources] = useState<SourceConnection[]>([]);
  const [editing, setEditing] = useState<SourceConnection | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ tone: "ok" | "error" | "warn"; text: string } | null>(null);

  // 表浏览与结构预览状态
  const [browseSource, setBrowseSource] = useState<SourceConnection | null>(null);
  const [tableQuery, setTableQuery] = useState("");
  // 两万张表的项目里一页 50 张要翻几百页，默认每页 200 张。
  const [tableLimit, setTableLimit] = useState(200);
  const [tablePage, setTablePage] = useState<TablePage | null>(null);
  const [tableLoading, setTableLoading] = useState(false);
  const [detail, setDetail] = useState<TableDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const resp = await api.get<{ connections: SourceConnection[] }>("/sources");
      setSources(resp.connections ?? []);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  function updateConfig(next: SourceConfig) {
    if (!editing) return;
    setEditing({ ...editing, config: next });
  }

  function updateConfigField(key: string, value: string) {
    if (!editing) return;
    updateConfig({ ...editing.config, [key]: value });
  }

  function handleDbTypeChange(nextType: string) {
    if (!editing) return;
    const fresh = newSource(nextType);
    setEditing({ ...fresh, id: editing.id, label: editing.label });
  }

  async function handleSave() {
    if (!editing) return;
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      // 新建时没有标识：不传 id，由服务端生成（空字符串不是有效的连接标识）。
      const payload = editing.id.trim() ? editing : Object.fromEntries(Object.entries(editing).filter(([key]) => key !== "id"));
      const resp = await api.put<{ connections: SourceConnection[] }>("/sources", { connection: payload });
      setSources(resp.connections ?? []);
      setEditing(null);
      setNotice({ tone: "ok", text: "数据源已保存。" });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleTest(source: SourceConnection) {
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const resp = await api.post<TestResult>("/sources/test", {
        db_type: source.dbType,
        config: source.config,
        source_id: source.id,
      });
      const ok = testSucceeded(resp);
      const detail = resp.message || (ok ? "连接正常，元数据与查询均可用。" : "连接检查未完全通过。");
      setNotice({
        tone: ok ? "ok" : resp.success ? "warn" : "error",
        text: `${ok ? "连通测试通过" : "连通测试未通过"}：${detail}`,
      });
    } catch (err) {
      setNotice({ tone: "error", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(id: string) {
    if (!window.confirm("确定删除该数据源吗？")) return;
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const resp = await api.post<{ connections: SourceConnection[] }>("/sources/delete", { id });
      setSources(resp.connections ?? []);
      if (editing?.id === id) setEditing(null);
      if (browseSource?.id === id) {
        setBrowseSource(null);
        setTablePage(null);
        setDetail(null);
      }
      setNotice({ tone: "ok", text: "数据源已删除。" });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function loadTables(source: SourceConnection, query = "", offset = 0, limit = tableLimit) {
    setBrowseSource(source);
    setTableLoading(true);
    setError("");
    setDetail(null);
    try {
      const resp = await api.post<TablePage>("/sources/tables", {
        source_id: source.id,
        query,
        offset,
        limit,
      });
      setTablePage(resp);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setTableLoading(false);
    }
  }

  async function inspectTable(tableName: string) {
    if (!browseSource) return;
    setDetailLoading(true);
    setError("");
    try {
      const resp = await api.get<TableDetail>(
        `/sources/${encodeURIComponent(browseSource.id)}/table?table=${encodeURIComponent(tableName)}`,
      );
      setDetail(resp);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setDetailLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="数据源配置"
        description="配置内网阿里云 MaxCompute (ODPS) 或其他关系型数据库。保存后可直接连通测试、浏览表结构与前 10 行样例，MCP 工具与分析任务将复用此处配置。"
        actions={
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </Button>
            <Button size="sm" variant="primary" onClick={() => setEditing(newSource("maxcompute"))}>
              <Plus className="h-3.5 w-3.5" />
              新增数据源
            </Button>
          </div>
        }
      />

      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone={notice.tone}>{notice.text}</Notice> : null}

      {editing ? (
        <Card title={editing.id ? `编辑数据源：${editing.label || editing.id}` : "新增数据源"}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="数据库类型" required>
              <Select value={editing.dbType} onChange={(e) => handleDbTypeChange(e.target.value)} disabled={Boolean(editing.id)}>
                {DB_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="显示名称">
              <Input
                value={editing.label}
                onChange={(e) => setEditing({ ...editing, label: e.target.value })}
                placeholder="例如：生产 ODPS 业务库"
              />
            </Field>

            {editing.dbType === "maxcompute" ? (
              <>
                {/* 字段名与应用一致：Endpoint、Project、Access Key 记在 host、database、user、password 里 */}
                <Field label="服务 Endpoint" required hint="例如 http://service.<region>.maxcompute.aliyun-inc.com/api">
                  <Input
                    value={textOf(editing.config, "host")}
                    onChange={(e) => updateConfigField("host", e.target.value)}
                    placeholder="http://service.../api"
                  />
                </Field>
                <Field label="Project 名称" required>
                  <Input
                    value={textOf(editing.config, "database")}
                    onChange={(e) => updateConfigField("database", e.target.value)}
                    placeholder="ODPS 项目名"
                  />
                </Field>
                <Field label="Access Key ID" required>
                  <Input
                    value={textOf(editing.config, "user")}
                    onChange={(e) => updateConfigField("user", e.target.value)}
                    placeholder="AccessKey ID"
                  />
                </Field>
                <Field label="Access Key Secret" required hint="编辑已有项时保持 __KEEP__ 不改原密钥">
                  <Input
                    type="password"
                    value={textOf(editing.config, "password")}
                    onChange={(e) => updateConfigField("password", e.target.value)}
                    placeholder="AccessKey Secret"
                  />
                </Field>
                <Field label="结果读取方式" hint="查询结果经 Instance Tunnel 还是旧 Result 接口读取；与网页版“数据库设置”里的同名项是同一项设置">
                  <Select
                    value={readModeOf(editing.config)}
                    onChange={(e) => updateConfig(withReadMode(editing.config, e.target.value as ReadMode))}
                  >
                    {READ_MODES.map((mode) => (
                      <option key={mode.value} value={mode.value}>
                        {mode.label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Tunnel Endpoint（私网推荐显式填写）" hint="区分于服务 Endpoint；留空时由服务端默认协商">
                  <Input
                    value={textOf(editing.config, "tunnel_endpoint")}
                    onChange={(e) => updateConfigField("tunnel_endpoint", e.target.value)}
                    placeholder="http://dt.<region>.maxcompute.aliyun-inc.com"
                  />
                </Field>
                <Field label="Logview Host（可选）" hint="生成任务诊断链接用的地址，不参与执行 SQL；留空用默认地址">
                  <Input
                    value={textOf(editing.config, "logview_host")}
                    onChange={(e) => updateConfigField("logview_host", e.target.value)}
                    placeholder="https://logview.aliyun.com"
                  />
                </Field>
                <Field label="Quota 名称（可选）">
                  <Input
                    value={textOf(editing.config, "quota_name")}
                    onChange={(e) => updateConfigField("quota_name", e.target.value)}
                    placeholder="默认留空"
                  />
                </Field>
                <Field label="Schema（可选）">
                  <Input
                    value={textOf(editing.config, "schema")}
                    onChange={(e) => updateConfigField("schema", e.target.value)}
                    placeholder="未启用 Schema 时留空"
                  />
                </Field>
                <div className="sm:col-span-2">
                  <Field label="连接属性（可选）" hint="每行 key=value；以 odps. 开头的项作为 SQL hint 传给 MaxCompute">
                    <Textarea
                      className="min-h-[72px] resize-y font-mono text-xs"
                      value={textOf(editing.config, "properties")}
                      onChange={(e) => updateConfigField("properties", e.target.value)}
                      placeholder={"odps.sql.allow.fullscan=true"}
                    />
                  </Field>
                </div>
              </>
            ) : (
              <>
                <Field label="主机地址" required>
                  <Input
                    value={textOf(editing.config, "host")}
                    onChange={(e) => updateConfigField("host", e.target.value)}
                    placeholder="127.0.0.1"
                  />
                </Field>
                <Field label="端口" required>
                  <Input
                    value={textOf(editing.config, "port")}
                    onChange={(e) => updateConfigField("port", e.target.value)}
                    placeholder={newConfig(editing.dbType).port as string}
                  />
                </Field>
                <Field label="数据库名" required>
                  <Input
                    value={textOf(editing.config, "database")}
                    onChange={(e) => updateConfigField("database", e.target.value)}
                  />
                </Field>
                <Field label="用户名" required>
                  <Input
                    value={textOf(editing.config, "user")}
                    onChange={(e) => updateConfigField("user", e.target.value)}
                  />
                </Field>
                <Field label="密码" hint="编辑已有项时保持 __KEEP__ 不改原密码">
                  <Input
                    type="password"
                    value={textOf(editing.config, "password")}
                    onChange={(e) => updateConfigField("password", e.target.value)}
                  />
                </Field>
                <div className="sm:col-span-2">
                  <Field label="连接属性（可选）" hint="每行 key=value，例如 connect_timeout=10、useSSL=true">
                    <Textarea
                      className="min-h-[72px] resize-y font-mono text-xs"
                      value={textOf(editing.config, "properties")}
                      onChange={(e) => updateConfigField("properties", e.target.value)}
                      placeholder={"connect_timeout=10"}
                    />
                  </Field>
                </div>
              </>
            )}
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" onClick={() => void handleSave()} disabled={busy}>
              保存
            </Button>
            <Button onClick={() => void handleTest(editing)} disabled={busy}>
              <Zap className="h-3.5 w-3.5" />
              连通测试
            </Button>
            <Button variant="ghost" onClick={() => setEditing(null)}>
              取消
            </Button>
          </div>
        </Card>
      ) : null}

      <Card title={`已保存数据源（${sources.length}）`}>
        {sources.length === 0 ? (
          <EmptyState text="尚未保存任何数据源。点击“新增数据源”接入 MaxCompute 或其他数据库。" />
        ) : (
          <div className="space-y-2.5">
            {sources.map((src) => (
              <div
                key={src.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-background p-3"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Database className="h-4 w-4 text-muted-foreground" />
                    <span className="font-medium text-sm">{src.label || src.id}</span>
                    <Badge>{src.dbType}</Badge>
                  </div>
                  <div className="break-all font-mono text-xs text-muted-foreground">
                    ID: {src.id}
                    {` · ${targetSummary(src.dbType, src.config)}`}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button size="sm" onClick={() => void handleTest(src)} disabled={busy}>
                    <Zap className="h-3.5 w-3.5" />
                    测试
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => {
                      setTableQuery("");
                      void loadTables(src, "", 0);
                    }}
                  >
                    <Eye className="h-3.5 w-3.5" />
                    浏览表
                  </Button>
                  <Button size="sm" onClick={() => setEditing({ ...src, config: { ...src.config } })}>
                    编辑
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void handleDelete(src.id)} disabled={busy}>
                    <Trash2 className="h-3.5 w-3.5 text-destructive" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {browseSource ? (
        <Card
          title={`数据表浏览：${browseSource.label || browseSource.id}`}
          description={
            tablePage
              ? `共可读 ${tablePage.total_available} 张表，匹配 ${tablePage.total_matched} 张（点击表名查看字段与前 10 行样例）`
              : "正在读取表列表…"
          }
        >
          <div className="mb-3 flex gap-2">
            <Input
              value={tableQuery}
              onChange={(e) => setTableQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void loadTables(browseSource, tableQuery, 0);
              }}
              placeholder="按表名或字段名关键字筛选…"
            />
            <Button onClick={() => void loadTables(browseSource, tableQuery, 0)} disabled={tableLoading}>
              <Search className="h-3.5 w-3.5" />
              查询
            </Button>
            <select
              aria-label="每页表数"
              className="h-9 rounded-md border border-input bg-background px-2 text-sm"
              value={tableLimit}
              onChange={(e) => {
                const limit = Number(e.target.value);
                setTableLimit(limit);
                void loadTables(browseSource, tableQuery, 0, limit);
              }}
            >
              {[50, 200, 500].map((size) => (
                <option key={size} value={size}>每页 {size} 张</option>
              ))}
            </select>
          </div>

          <div className="grid gap-4 lg:grid-cols-12">
            <div className="lg:col-span-4 space-y-2">
              <div className="max-h-96 overflow-y-auto scroll-thin rounded-md border bg-background divide-y">
                {tableLoading ? (
                  <div className="p-4 text-xs text-muted-foreground">正在加载表名…</div>
                ) : tablePage && tablePage.tables.length > 0 ? (
                  tablePage.tables.map((t) => (
                    <button
                      key={t.name}
                      type="button"
                      onClick={() => void inspectTable(t.name)}
                      className={`w-full px-3 py-2 text-left font-mono text-xs hover:bg-secondary cursor-pointer ${
                        detail?.table_name === t.name ? "bg-secondary font-semibold" : ""
                      }`}
                    >
                      {t.display_name || t.name}
                    </button>
                  ))
                ) : (
                  <div className="p-4 text-xs text-muted-foreground">无匹配的表</div>
                )}
              </div>
              {tablePage && (tablePage.offset > 0 || tablePage.has_more) ? (
                <div className="flex justify-between text-xs">
                  <Button
                    size="sm"
                    disabled={tablePage.offset === 0 || tableLoading}
                    onClick={() => void loadTables(browseSource, tableQuery, Math.max(0, tablePage.offset - tablePage.limit))}
                  >
                    上一页
                  </Button>
                  <Button
                    size="sm"
                    disabled={!tablePage.has_more || tableLoading}
                    onClick={() => void loadTables(browseSource, tableQuery, tablePage.offset + tablePage.limit)}
                  >
                    下一页
                  </Button>
                </div>
              ) : null}
            </div>

            <div className="lg:col-span-8 space-y-3">
              {detailLoading ? (
                <div className="rounded-md border p-6 text-xs text-muted-foreground">正在读取表结构与样例数据…</div>
              ) : detail ? (
                <>
                  <div className="rounded-md border bg-background p-3">
                    <div className="font-mono text-sm font-semibold">
                      {detail.schema ? `${detail.schema}.` : ""}
                      {detail.table_name}
                    </div>
                    {detail.comment ? <div className="mt-1 text-xs text-muted-foreground">{detail.comment}</div> : null}
                    <div className="mt-3 max-h-56 overflow-auto scroll-thin">
                      <table className="w-full text-xs border-collapse">
                        <thead>
                          <tr className="bg-card text-left">
                            <th className="border px-2 py-1">字段名</th>
                            <th className="border px-2 py-1">类型</th>
                            <th className="border px-2 py-1">注释</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.columns.map((c) => (
                            <tr key={c.name}>
                              <td className="border px-2 py-1 font-mono">{c.name}</td>
                              <td className="border px-2 py-1 font-mono text-muted-foreground">{c.type}</td>
                              <td className="border px-2 py-1">{c.comment}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {detail.sample_rows && detail.sample_rows.columns.length > 0 ? (
                    <div className="rounded-md border bg-background p-3">
                      <div className="mb-2 text-xs font-medium">
                        样例数据（最多 10 行，实际 {detail.sample_rows.rows.length} 行）
                      </div>
                      <div className="max-h-64 overflow-auto scroll-thin">
                        <table className="w-full text-xs border-collapse">
                          <thead>
                            <tr className="bg-card text-left">
                              {detail.sample_rows.columns.map((col) => (
                                <th key={col} className="border px-2 py-1 font-mono whitespace-nowrap">
                                  {col}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {detail.sample_rows.rows.map((row, idx) => (
                              <tr key={idx}>
                                {detail.sample_rows!.columns.map((col) => (
                                  <td key={col} className="border px-2 py-1 font-mono whitespace-nowrap max-w-[240px] truncate">
                                    {row[col] === null || row[col] === undefined ? "" : String(row[col])}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  ) : null}
                </>
              ) : (
                <EmptyState text="点击左侧表名查看字段结构与前 10 行只读样例。" />
              )}
            </div>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
