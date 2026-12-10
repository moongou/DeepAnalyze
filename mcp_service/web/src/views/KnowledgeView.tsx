import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { RefreshCw, Search, Upload } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import { importNotice, type ImportNotice } from "../lib/knowledge-import";
import type { KnowledgeStats } from "../lib/types";
import { Badge, Button, Card, EmptyState, Field, Input, Notice, PageHeader } from "../components/ui";
import { DescriptionsSection } from "./DescriptionsSection";

type Section = "knowledge" | "descriptions";

/** 「业务知识」下有两块：离线业务知识库（结构化的表、字段与代码）和表业务描述（整表的粒度、口径与注意事项）。 */
function SectionTabs({ section, onChange }: { section: Section; onChange: (next: Section) => void }) {
  const tabs: ReadonlyArray<[Section, string]> = [["knowledge", "离线业务知识库"], ["descriptions", "表业务描述"]];
  return (
    <div className="flex gap-1 rounded-md border bg-card/60 p-1 sm:w-fit">
      {tabs.map(([key, label]) => (
        <button
          key={key} type="button" aria-pressed={section === key} onClick={() => onChange(key)}
          className={`rounded px-3 py-1.5 text-sm font-medium transition-opacity cursor-pointer ${
            section === key ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-secondary"
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export function KnowledgeView() {
  const [section, setSection] = useState<Section>("knowledge");
  const [stats, setStats] = useState<KnowledgeStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<ImportNotice | null>(null);
  const [namespace, setNamespace] = useState("default");
  const [file, setFile] = useState<File | null>(null);

  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Record<string, unknown>[] | null>(null);

  async function load() {
    setLoading(true);
    setError("");
    await refreshStats();
    setLoading(false);
  }

  /** 只刷新统计数字，不动页面上的提示文字。 */
  async function refreshStats() {
    try {
      const resp = await api.get<{ stats: KnowledgeStats }>("/knowledge");
      setStats(resp.stats);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleUpload(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("请先选择要导入的业务字典或口径文件（支持 XLSX/XLS/CSV/MD/TXT/DOCX）。");
      return;
    }
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("namespace", namespace.trim() || "default");
      const resp = await api.upload<{ file: string; result: Record<string, unknown>; stats: KnowledgeStats }>(
        "/knowledge/ingest",
        form,
      );
      setStats(resp.stats);
      setFile(null);
      setNotice(importNotice(resp.file, resp.result));
    } catch (err) {
      // 导入失败时应用已经把这次失败记进知识库：刷新统计让“失败”计数跟上，失败原因留在页面上。
      const message = errorMessage(err);
      setError(message);
      await refreshStats();
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSearch(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setBusy(true);
    setError("");
    try {
      const resp = await api.get<{ hits: Record<string, unknown>[] }>(
        `/knowledge/search?q=${encodeURIComponent(query.trim())}&limit=10`,
      );
      setHits(resp.hits ?? []);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="业务知识"
        description="离线业务知识库与表业务描述都保存在本机、随账户隔离。未导入时分析照常运行；导入后，分析与 SQL 生成会自动参考。"
        actions={
          <Button size="sm" onClick={() => void load()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </Button>
        }
      />

      <SectionTabs section={section} onChange={setSection} />
      {section === "descriptions" ? <DescriptionsSection /> : null}

      {section === "knowledge" ? (
        <>
      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone={notice.warn ? "warn" : "ok"}>{notice.text}</Notice> : null}

      {stats ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <div className="text-xs text-muted-foreground">检索状态</div>
            <div className="mt-2">
              <Badge tone={stats.enabled ? "ok" : "neutral"}>{stats.enabled ? "已启用" : "未启用"}</Badge>
            </div>
            <div className="mt-1 text-xs text-muted-foreground">
              FTS5：{stats.fts_available ? "可用" : "不可用"}
            </div>
          </Card>
          <Card>
            <div className="text-xs text-muted-foreground">已导入文档</div>
            <div className="mt-2 text-lg font-semibold">{stats.ready_documents ?? stats.documents ?? 0}</div>
            <div className="mt-1 text-xs text-muted-foreground">失败：{stats.failed_documents ?? 0}</div>
          </Card>
          <Card>
            <div className="text-xs text-muted-foreground">表 / 字段条目</div>
            <div className="mt-2 text-lg font-semibold">
              {stats.tables ?? 0} / {stats.fields ?? 0}
            </div>
            <div className="mt-1 text-xs text-muted-foreground">规则/口径：{stats.rules ?? 0}</div>
          </Card>
          <Card>
            <div className="text-xs text-muted-foreground">总条目数</div>
            <div className="mt-2 text-lg font-semibold">{stats.entries ?? 0}</div>
            <div className="mt-1 text-xs text-muted-foreground">
              知识域：{Array.isArray(stats.namespaces) && stats.namespaces.length ? stats.namespaces.join("、") : "无"}
            </div>
          </Card>
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="上传导入单文件" description="单文件上限 32 MB，只按规则解析；大批量资料可用命令行导入。">
          <form onSubmit={handleUpload} className="space-y-3">
            <Field label="知识域（namespace）">
              <Input value={namespace} onChange={(e) => setNamespace(e.target.value)} placeholder="default" />
            </Field>
            <Field label="选择文件">
              <input
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="block w-full text-xs file:mr-3 file:rounded-md file:border file:bg-secondary file:px-3 file:py-1.5 file:text-xs file:font-medium cursor-pointer"
              />
            </Field>
            <Button type="submit" variant="primary" disabled={busy || !file}>
              <Upload className="h-3.5 w-3.5" />
              {busy ? "导入中…" : "导入知识库"}
            </Button>
          </form>
        </Card>

        <Card title="检索验证" description="测试关键字是否能命中已导入的表名、字段说明或业务口径。">
          <form onSubmit={handleSearch} className="flex gap-2">
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="输入中文表名、字段名或业务术语…"
            />
            <Button type="submit" disabled={busy || !query.trim()}>
              <Search className="h-3.5 w-3.5" />
              检索
            </Button>
          </form>
          <div className="mt-3 space-y-2 max-h-80 overflow-y-auto scroll-thin">
            {hits === null ? (
              <EmptyState text="输入关键词测试知识检索。" />
            ) : hits.length === 0 ? (
              <EmptyState text="未命中任何知识条目。" />
            ) : (
              hits.map((hit, idx) => (
                <div key={idx} className="rounded-md border bg-background p-2.5 text-xs space-y-1">
                  <div className="flex flex-wrap items-center gap-2 font-medium">
                    <span>{String(hit.title ?? hit.table_name ?? hit.name ?? `命中 #${idx + 1}`)}</span>
                    {hit.entry_type ? <Badge>{String(hit.entry_type)}</Badge> : null}
                  </div>
                  <div className="text-muted-foreground whitespace-pre-wrap break-words">
                    {String(hit.snippet ?? hit.content ?? hit.description ?? JSON.stringify(hit))}
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>
        </>
      ) : null}
    </div>
  );
}
