/** 「表业务描述」：上传或粘贴关于数据表的资料，由应用的解析模型整理成每张表的描述，确认后分析时作为关键指导。
 *  数据与规则都在应用里（管理接口原样转交应用的 /api/table-descriptions），这里只做界面。 */
import { useEffect, useRef, useState } from "react";
import { RefreshCw, Upload } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import {
  DOCUMENT_STATUS, JOB_DOCUMENT_STATUS, JOB_STATUS, anchorLabel, droppedText, fileRejection, jobActive,
  preferredSource, splitAliases, uploadSummary,
  type DescriptionContent, type DescriptionItem, type DescriptionLink, type DescriptionStats, type DocumentItem,
  type Job, type UploadResult,
} from "../lib/descriptions";
import { Badge, Button, Card, EmptyState, Field, Input, Notice, Select, Textarea } from "../components/ui";

const PREFIX = "/descriptions";
const PAGE_SIZE = 20;
const POLL_MS = 1500;
const EMPTY: DescriptionContent = {
  name: "", business_name: "", aliases: [], summary: "", grain: "", caliber: "", caveats: "", fields: [],
};
const TEXT_PARTS: ReadonlyArray<{ key: "summary" | "grain" | "caliber" | "caveats"; label: string; hint: string }> = [
  { key: "summary", label: "摘要", hint: "这张表是什么，一两句话" },
  { key: "grain", label: "粒度", hint: "一行代表什么" },
  { key: "caliber", label: "口径", hint: "统计范围、计算规则、筛选条件、时间口径、单位" },
  { key: "caveats", label: "注意事项", hint: "空值、重复、时效、关联限制等" },
];

type Overview = {
  stats: DescriptionStats;
  model: string;
  formats: string[];
  limits: { file_bytes: number; text_chars: number; files_per_batch: number; chunk_chars: number };
  job: Job | null;
};
type Source = { id: string; label: string; dbType: string };

function contentOf(item: DescriptionItem | null): DescriptionContent {
  return {
    name: item?.name || "", business_name: item?.business_name || "", aliases: [...(item?.aliases || [])],
    summary: item?.summary || "", grain: item?.grain || "", caliber: item?.caliber || "", caveats: item?.caveats || "",
    fields: (item?.fields || []).map((field) => ({ name: field.name, meaning: field.meaning, codes: field.codes })),
  };
}

export function DescriptionsSection() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteText, setPasteText] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [linkFilter, setLinkFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState<DescriptionItem[]>([]);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<DescriptionItem | null>(null);
  const [form, setForm] = useState<DescriptionContent>(EMPTY);
  const [aliases, setAliases] = useState("");
  const [physical, setPhysical] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const fileInput = useRef<HTMLInputElement | null>(null);
  const importInput = useRef<HTMLInputElement | null>(null);

  const stats = overview?.stats;
  const organizing = jobActive(job);

  async function loadOverview() {
    const [data, docs] = await Promise.all([
      api.get<Overview>(`${PREFIX}/stats`), api.get<{ documents: DocumentItem[] }>(`${PREFIX}/documents`),
    ]);
    setOverview(data);
    setDocuments(docs.documents || []);
    setJob((previous) => (jobActive(previous) ? previous : data.job));
  }

  async function loadList() {
    const params = new URLSearchParams({ offset: String(offset), limit: String(PAGE_SIZE) });
    if (query.trim()) params.set("q", query.trim());
    if (status) params.set("status", status);
    if (linkFilter) params.set("link", linkFilter);
    const page = await api.get<{ total: number; items: DescriptionItem[] }>(`${PREFIX}/tables?${params.toString()}`);
    setItems(page.items || []);
    setTotal(page.total || 0);
  }

  async function refresh() {
    await Promise.all([loadOverview(), loadList()]);
  }

  async function run(action: () => Promise<void>, done = "") {
    setBusy(true);
    setError("");
    try {
      await action();
      if (done) setNotice(done);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void (async () => {
      try {
        const [data, docs, stored] = await Promise.all([
          api.get<Overview>(`${PREFIX}/stats`), api.get<{ documents: DocumentItem[] }>(`${PREFIX}/documents`),
          api.get<{ connections: Source[] }>("/sources"),
        ]);
        setOverview(data);
        setDocuments(docs.documents || []);
        setSources(stored.connections || []);
        setJob(data.job);
      } catch (err) {
        setError(errorMessage(err));
      }
    })();
  }, []);

  useEffect(() => {
    let current = true;
    void loadList().catch((err) => {
      if (current) setError(errorMessage(err));
    });
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, status, linkFilter, offset]);

  useEffect(() => {
    if (!organizing || !job) return;
    const timer = window.setInterval(() => {
      void api.get<{ job: Job }>(`${PREFIX}/jobs/${encodeURIComponent(job.id)}`)
        .then((result) => {
          setJob(result.job);
          if (!jobActive(result.job)) void refresh().catch((err) => setError(errorMessage(err)));
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [organizing, job?.id]);

  useEffect(() => {
    setForm(contentOf(selected));
    setAliases((selected?.aliases || []).join("，"));
    setPhysical("");
    setSuggestions([]);
    setSourceId(preferredSource(sources, selected?.links || []));
    // 只在换了一条描述时装入表单
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.id, sources.length]);

  useEffect(() => {
    if (!sourceId || !physical.trim()) {
      setSuggestions([]);
      return;
    }
    const timer = window.setTimeout(() => {
      // 只读这个数据源的表名清单来找候选；不取业务数据。
      void api.post<{ tables?: { name: string }[] }>("/sources/tables", {
        source_id: sourceId, query: physical.trim(), offset: 0, limit: 10,
      }).then((result) => setSuggestions((result.tables || []).map((table) => table.name)))
        .catch(() => setSuggestions([]));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [sourceId, physical]);

  const change = (patch: Partial<DescriptionContent>) => setForm((current) => ({ ...current, ...patch }));

  async function upload() {
    if (!files.length) return;
    const picked = files;
    setFiles([]);
    // 明确不收的格式在这里就说明，不发往后端；其余文件一次交给应用。
    const form = new FormData();
    const results: UploadResult[] = [];
    picked.forEach((file) => {
      const reason = fileRejection(file.name, overview?.formats || []);
      if (reason) results.push({ filename: file.name, ok: false, error: reason });
      else form.append("files", file, file.name);
    });
    if (form.getAll("files").length) {
      const response = await api.upload<{ results: UploadResult[] }>(`${PREFIX}/documents`, form);
      results.push(...(response.results || []));
    }
    await loadOverview();
    const ids = results.filter((item) => item.ok && item.id).map((item) => item.id as string);
    if (ids.length) {
      setJob((await api.post<{ job: Job }>(`${PREFIX}/organize`, { document_ids: ids })).job);
    }
    setNotice(uploadSummary(results));
  }

  async function paste() {
    const response = await api.post<{ document: DocumentItem }>(`${PREFIX}/documents/text`, {
      title: pasteTitle.trim() || "粘贴文本", text: pasteText,
    });
    setPasteTitle("");
    setPasteText("");
    await loadOverview();
    setJob((await api.post<{ job: Job }>(`${PREFIX}/organize`, { document_ids: [response.document.id] })).job);
  }

  async function organize(ids: string[]) {
    if (!ids.length) return;
    setJob((await api.post<{ job: Job }>(`${PREFIX}/organize`, { document_ids: ids })).job);
  }

  async function open(id: string) {
    setSelected((await api.get<{ table: DescriptionItem }>(`${PREFIX}/tables/${encodeURIComponent(id)}`)).table);
  }

  async function save() {
    const body = { ...form, name: form.name.trim(), aliases: splitAliases(aliases) };
    const saved = selected?.id
      ? (await api.patch<{ table: DescriptionItem }>(`${PREFIX}/tables/${encodeURIComponent(selected.id)}`, body)).table
      : (await api.post<{ table: DescriptionItem }>(`${PREFIX}/tables`, body)).table;
    setSelected(saved);
    await refresh();
  }

  async function setStatusOf(id: string, next: "draft" | "confirmed") {
    setSelected((await api.post<{ table: DescriptionItem }>(`${PREFIX}/tables/${encodeURIComponent(id)}/status`, { status: next })).table);
    await refresh();
  }

  async function link() {
    if (!selected?.id || !sourceId || !physical.trim()) return;
    await api.post(`${PREFIX}/tables/${encodeURIComponent(selected.id)}/link`, { source_id: sourceId, physical: physical.trim() });
    setPhysical("");
    await open(selected.id);
    await loadList();
  }

  async function unlink(source: string) {
    if (!selected?.id) return;
    await api.post(`${PREFIX}/tables/${encodeURIComponent(selected.id)}/unlink`, { source_id: source });
    await open(selected.id);
    await loadList();
  }

  async function remove(id: string) {
    await api.delete(`${PREFIX}/tables/${encodeURIComponent(id)}`);
    setSelected(null);
    await refresh();
  }

  async function saveSettings(enabled: boolean, confirmedOnly: boolean) {
    await api.post(`${PREFIX}/settings`, { enabled, confirmed_only: confirmedOnly });
    setOverview((current) => (current ? { ...current, stats: { ...current.stats, enabled, confirmed_only: confirmedOnly } } : current));
  }

  async function exportJson() {
    const payload = (await api.get<{ export: unknown }>(`${PREFIX}/export`)).export;
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `表描述-${new Date().toISOString().slice(0, 10)}.json`;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function importJson(file: File) {
    let payload: unknown;
    try {
      payload = JSON.parse(await file.text());
    } catch {
      throw new Error("这个文件不是有效的 JSON。");
    }
    const result = await api.post<{ result: { created: number; updated: number; skipped: number } }>(`${PREFIX}/import`, payload);
    await refresh();
    setNotice(`导入完成：新建 ${result.result.created} 条，更新 ${result.result.updated} 条，内容未变 ${result.result.skipped} 条。`);
  }

  const unfinished = (job?.documents || [])
    .filter((item) => item.status === "pending" || item.status === "failed")
    .map((item) => item.document_id);

  return (
    <div className="space-y-4">
      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone="ok">{notice}</Notice> : null}

      <Card
        title="表业务描述"
        description="上传 Word、Excel、CSV、文本等关于数据表的业务说明，由应用的解析模型整理成每张表的粒度、口径、注意事项和字段释义。确认后，分析时模型会先读这些描述再确定口径、写 SQL。"
        actions={
          <Button size="sm" disabled={busy} onClick={() => void run(refresh)}>
            <RefreshCw className="h-3.5 w-3.5" />
            刷新
          </Button>
        }
      >
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted-foreground">
          <span>整理模型：{overview ? (overview.model || "尚未设置（在“大模型”里设置分析模型或解析模型）") : "读取中…"}</span>
          <span>资料 {documents.length} 份 · 表描述 {stats ? stats.tables.draft + stats.tables.confirmed : 0} 条（待确认 {stats?.tables.draft ?? 0}，已确认 {stats?.tables.confirmed ?? 0}）</span>
          <span className="text-amber-700 dark:text-amber-400">不做 PDF 识别；整理会把资料文字发给解析模型。</span>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-5 text-xs">
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              aria-label="在分析中使用"
              checked={stats?.enabled ?? true}
              disabled={!stats || busy}
              onChange={(event) => void run(() => saveSettings(event.target.checked, stats?.confirmed_only ?? false))}
            />
            在分析中使用
          </label>
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              aria-label="仅使用已确认的表描述"
              checked={stats?.confirmed_only ?? false}
              disabled={!stats || busy}
              onChange={(event) => void run(() => saveSettings(stats?.enabled ?? true, event.target.checked))}
            />
            仅使用已确认的表描述
          </label>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(exportJson)}>导出</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => importInput.current?.click()}>导入</Button>
          <input
            ref={importInput} type="file" accept=".json,application/json" aria-label="导入文件" className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void run(() => importJson(file));
            }}
          />
        </div>
      </Card>

      <Card title="添加资料">
        <div className="space-y-3">
          <Field label="资料文件" hint={`可多选，单文件不超过 ${overview ? Math.round(overview.limits.file_bytes / 1048576) : 25} MB、文字不超过 ${overview ? Math.round(overview.limits.text_chars / 10000) : 12} 万字符；上传后自动开始整理。`}>
            <input
              ref={fileInput} type="file" multiple aria-label="资料文件"
              accept={(overview?.formats || []).join(",")}
              className="block w-full text-xs file:mr-3 file:rounded-md file:border file:bg-secondary file:px-3 file:py-1.5 file:text-xs file:font-medium cursor-pointer"
              onChange={(event) => {
                setFiles((current) => [...current, ...Array.from(event.target.files || [])]);
                event.target.value = "";
              }}
            />
          </Field>
          {files.length ? (
            <ul className="space-y-1 text-xs">
              {files.map((file, index) => (
                <li key={`${file.name}:${file.size}:${index}`} className="flex items-center justify-between gap-2 rounded-md border bg-background px-2 py-1">
                  <span className="break-all">{file.name}（{Math.ceil(file.size / 1024)} KB）</span>
                  <Button size="sm" variant="ghost" aria-label={`移除 ${file.name}`} onClick={() => setFiles((current) => current.filter((_, at) => at !== index))}>
                    移除
                  </Button>
                </li>
              ))}
            </ul>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary" disabled={busy || organizing || !files.length}
              onClick={() => void run(upload)}
            >
              <Upload className="h-3.5 w-3.5" />
              {busy ? "处理中…" : "上传并整理"}
            </Button>
            <Button disabled={busy} onClick={() => { setSelected({ ...EMPTY, id: "", status: "confirmed", origin: "manual", version: 0, updated_at: "", evidence_count: 0, links: [], linked: false }); }}>
              手工新建表描述
            </Button>
          </div>
          <div className="grid gap-3 border-t pt-3 lg:grid-cols-2">
            <Field label="或者粘贴文字">
              <Input value={pasteTitle} aria-label="粘贴资料的标题" placeholder="给这段文字起个名字（可不填）" onChange={(event) => setPasteTitle(event.target.value)} />
              <Textarea
                value={pasteText} rows={4} aria-label="粘贴的资料" className="mt-2"
                placeholder={"例如：\ndwd_cus_decl_d 报关单明细表，一票报关单的一个商品项一行。\n统计报关单数量要按 decl_no 去重；金额单位是美元。"}
                onChange={(event) => setPasteText(event.target.value)}
              />
              <Button
                variant="primary" className="mt-2" disabled={busy || organizing || !pasteText.trim()}
                onClick={() => void run(paste, "已保存为资料，正在整理。")}
              >
                保存为资料并整理
              </Button>
            </Field>
            <div className="space-y-2 text-xs text-muted-foreground">
              <div>整理规则</div>
              <ul className="list-disc space-y-1 pl-4">
                <li>表名、字段名和引文必须在资料原文里逐字出现，否则不采用。</li>
                <li>整理结果先是“待确认”；保存或确认后记为“已确认”，再次整理不会覆盖已确认的内容。</li>
                <li>描述只有对应到已保存数据源的物理表，才会在分析时用到；名字对不上时可以手动关联。</li>
                <li>解析模型首次失败即停止这一批，已完成的保留，其余可以重试。</li>
              </ul>
            </div>
          </div>
        </div>
      </Card>

      {job ? (
        <Card
          title={`整理进度 · ${JOB_STATUS[job.status] || job.status}${job.status === "running" && job.current ? `：${job.current}` : ""}`}
          actions={
            <div className="flex gap-2">
              {organizing ? (
                <Button
                  size="sm" disabled={busy}
                  onClick={() => void run(async () => setJob((await api.post<{ job: Job }>(`${PREFIX}/jobs/${encodeURIComponent(job.id)}/cancel`)).job))}
                >
                  停止
                </Button>
              ) : null}
              <Button size="sm" disabled={busy || organizing || job.status === "done"} onClick={() => void run(() => organize(unfinished))}>
                重试未完成的资料
              </Button>
            </div>
          }
        >
          <div className="h-1.5 w-full overflow-hidden rounded bg-secondary" role="progressbar" aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.done}>
            <div className="h-full bg-primary transition-all" style={{ width: `${job.total ? Math.round((100 * job.done) / job.total) : 0}%` }} />
          </div>
          <div className="mt-2 text-xs text-muted-foreground">
            {job.done} / {job.total} 份{job.model ? ` · ${job.model}` : ""}
            {organizing ? " · 整理进行中，结束后才能再次发起。" : ""}
          </div>
          {job.status === "failed" ? <Notice tone="error">{job.error}</Notice> : null}
          <ul className="mt-2 space-y-1 text-xs">
            {job.documents.map((item) => (
              <li key={`${job.id}:${item.document_id}`} className="flex flex-wrap items-center gap-2">
                <span className="break-all">{item.filename}</span>
                <Badge tone={item.status === "done" ? "ok" : item.status === "failed" ? "error" : "neutral"}>
                  {JOB_DOCUMENT_STATUS[item.status] || item.status}
                </Badge>
                {item.status === "running" || item.status === "done" ? <span className="text-muted-foreground">{item.chunks_done}/{item.chunks_total} 段</span> : null}
                {item.status === "done" ? <span className="text-muted-foreground">整理出 {item.tables} 张表</span> : null}
                {droppedText(item.dropped) ? <span className="text-muted-foreground">未采用：{droppedText(item.dropped)}</span> : null}
                {item.error ? <span className="break-all text-destructive">{item.error}</span> : null}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <Card title={`资料（${documents.length}）`}>
        {documents.length === 0 ? (
          <EmptyState text="还没有上传资料。" />
        ) : (
          <ul className="space-y-1 text-xs">
            {documents.map((entry) => (
              <li key={entry.id} className="flex flex-wrap items-center gap-2 rounded-md border bg-background p-2">
                <span className="break-all">{entry.filename}</span>
                <Badge tone={entry.status === "organized" ? "ok" : entry.status === "failed" ? "error" : "neutral"}>
                  {DOCUMENT_STATUS[entry.status] || entry.status}
                </Badge>
                <span className="text-muted-foreground">
                  {entry.chars} 字{entry.status === "organized" ? ` · 整理出 ${entry.tables} 张表` : ""}
                </span>
                {entry.error ? <span className="break-all text-destructive">{entry.error}</span> : null}
                <span className="ml-auto flex shrink-0 gap-1">
                  <Button size="sm" variant="ghost" disabled={busy || organizing} onClick={() => void run(() => organize([entry.id]))}>
                    {entry.status === "organized" ? "重新整理" : "整理"}
                  </Button>
                  <Button
                    size="sm" variant="ghost" aria-label={`删除资料 ${entry.filename}`} disabled={busy}
                    onClick={() => {
                      if (window.confirm(`删除资料《${entry.filename}》？由它整理出的表描述会保留，只是不能再对照原文。`)) {
                        void run(async () => {
                          await api.delete(`${PREFIX}/documents/${encodeURIComponent(entry.id)}`);
                          await loadOverview();
                        }, "资料已删除。");
                      }
                    }}
                  >
                    删除
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="表描述">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[220px] flex-1">
            <Field label="检索">
              <Input value={query} aria-label="检索表描述" placeholder="按表名、业务名、字段或描述内容检索" onChange={(event) => { setQuery(event.target.value); setOffset(0); }} />
            </Field>
          </div>
          <Field label="状态">
            <Select value={status} aria-label="按状态筛选" onChange={(event) => { setStatus(event.target.value); setOffset(0); }}>
              <option value="">全部状态</option>
              <option value="draft">待确认</option>
              <option value="confirmed">已确认</option>
            </Select>
          </Field>
          <Field label="对应情况">
            <Select value={linkFilter} aria-label="按对应情况筛选" onChange={(event) => { setLinkFilter(event.target.value); setOffset(0); }}>
              <option value="">全部</option>
              <option value="linked">已对应到物理表</option>
              <option value="unlinked">未对应</option>
            </Select>
          </Field>
          <span className="pb-2 text-xs text-muted-foreground">共 {total} 条</span>
          <span className="ml-auto flex items-center gap-1 pb-1.5 text-xs">
            <Button size="sm" variant="ghost" disabled={offset <= 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>上一页</Button>
            <span className="text-muted-foreground">第 {Math.floor(offset / PAGE_SIZE) + 1} / {Math.max(1, Math.ceil(total / PAGE_SIZE))} 页</span>
            <Button size="sm" variant="ghost" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>下一页</Button>
          </span>
        </div>
        <div className="mt-3 space-y-1">
          {items.length === 0 ? (
            <EmptyState text={query || status || linkFilter ? "没有符合条件的表描述。" : "还没有表描述：上传资料整理，或手工新建。"} />
          ) : items.map((item) => (
            <button
              key={item.id} type="button" aria-label={`打开表描述 ${item.name}`}
              className="flex w-full flex-wrap items-center gap-2 rounded-md border bg-background p-2 text-left text-xs hover:bg-secondary cursor-pointer"
              onClick={() => void run(() => open(item.id))}
            >
              <span className="break-all font-mono font-medium">{item.name}</span>
              {item.business_name ? <span>{item.business_name}</span> : null}
              <Badge tone={item.status === "confirmed" ? "ok" : "neutral"}>{item.status === "confirmed" ? "已确认" : "待确认"}</Badge>
              {item.links.length ? (
                <span className="break-all text-muted-foreground">
                  {item.links.slice(0, 2).map((link: DescriptionLink) => `${link.label || link.source_id} › ${link.physical}${link.manual ? "（人工）" : ""}`).join("；")}
                  {item.links.length > 2 ? ` 等 ${item.links.length} 处` : ""}
                </span>
              ) : (
                <span className="text-amber-700 dark:text-amber-400">未对应到物理表</span>
              )}
              <span className="ml-auto shrink-0 text-muted-foreground">{item.fields.length} 个字段释义 · 出处 {item.evidence_count} 处</span>
            </button>
          ))}
        </div>
      </Card>

      {selected ? (
        <Card
          title={selected.id ? selected.name : "新表描述"}
          description={selected.id
            ? `${selected.origin === "model" ? "由解析模型整理" : "手工新建"} · 第 ${selected.version} 版 · 出处 ${selected.evidence_count ?? selected.evidence?.length ?? 0} 处`
            : "手写的描述直接记为已确认。"}
          actions={
            <div className="flex flex-wrap gap-2">
              {selected.id && selected.status === "draft" ? (
                <Button size="sm" disabled={busy} onClick={() => void run(() => setStatusOf(selected.id, "confirmed"), "已确认。")}>确认</Button>
              ) : null}
              {selected.id && selected.status === "confirmed" ? (
                <Button size="sm" disabled={busy} onClick={() => void run(() => setStatusOf(selected.id, "draft"), "已撤销确认。")}>撤销确认</Button>
              ) : null}
              <Button size="sm" variant="primary" disabled={busy || !form.name.trim()} onClick={() => void run(save, selected.id ? "已保存，记为已确认。" : "已新建表描述（已确认）。")}>
                {selected.id ? "保存（记为已确认）" : "新建（记为已确认）"}
              </Button>
              {selected.id ? (
                <Button
                  size="sm" variant="danger" disabled={busy}
                  onClick={() => {
                    if (window.confirm(`删除“${selected.name}”的表描述？出处和版本会一并删除，不影响资料原件。`)) void run(() => remove(selected.id), "已删除。");
                  }}
                >
                  删除
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" onClick={() => setSelected(null)}>关闭</Button>
            </div>
          }
        >
          <div className="grid gap-3 lg:grid-cols-2">
            <Field label="表名（资料里的写法）"><Input value={form.name} aria-label="表名" onChange={(event) => change({ name: event.target.value })} /></Field>
            <Field label="业务名"><Input value={form.business_name} aria-label="业务名" onChange={(event) => change({ business_name: event.target.value })} /></Field>
            <div className="lg:col-span-2">
              <Field label="别名（用逗号或顿号分开，分析时用这些名字也能找到这张表）">
                <Input value={aliases} aria-label="别名" onChange={(event) => setAliases(event.target.value)} />
              </Field>
            </div>
            {TEXT_PARTS.map((part) => (
              <div key={part.key} className="lg:col-span-2">
                <Field label={part.label} hint={part.hint}>
                  <Textarea value={form[part.key]} rows={part.key === "caliber" ? 3 : 2} aria-label={part.label} onChange={(event) => change({ [part.key]: event.target.value })} />
                </Field>
              </div>
            ))}
          </div>

          <div className="mt-4 space-y-2">
            <div className="flex items-center justify-between text-xs font-medium">
              <span>字段释义（{form.fields.length} 个）</span>
              <Button size="sm" variant="ghost" onClick={() => change({ fields: [...form.fields, { name: "", meaning: "", codes: "" }] })}>添加字段</Button>
            </div>
            {form.fields.length === 0 ? <div className="text-xs text-muted-foreground">还没有字段释义。</div> : null}
            {form.fields.map((field, index) => (
              <div key={index} className="grid grid-cols-[1fr_1.4fr_1.4fr_auto] items-center gap-2">
                <Input value={field.name} aria-label={`第 ${index + 1} 个字段名`} placeholder="字段名" className="font-mono text-xs" onChange={(event) => change({ fields: form.fields.map((item, at) => (at === index ? { ...item, name: event.target.value } : item)) })} />
                <Input value={field.meaning} aria-label={`第 ${index + 1} 个字段含义`} placeholder="含义" className="text-xs" onChange={(event) => change({ fields: form.fields.map((item, at) => (at === index ? { ...item, meaning: event.target.value } : item)) })} />
                <Input value={field.codes} aria-label={`第 ${index + 1} 个字段代码`} placeholder="代码或取值，例如 0110=一般贸易" className="text-xs" onChange={(event) => change({ fields: form.fields.map((item, at) => (at === index ? { ...item, codes: event.target.value } : item)) })} />
                <Button size="sm" variant="ghost" aria-label={`删除第 ${index + 1} 个字段`} onClick={() => change({ fields: form.fields.filter((_, at) => at !== index) })}>删除</Button>
              </div>
            ))}
          </div>

          <div className="mt-4 space-y-2 border-t pt-3">
            <div className="text-xs font-medium">对应的物理表</div>
            {selected.links.length === 0 ? (
              <div className="text-xs text-amber-700 dark:text-amber-400">
                还没有对应到任何已保存的数据源：分析时不会用到这条描述。名字与物理表对不上时，可以在下面手动关联。
              </div>
            ) : null}
            {selected.links.map((link: DescriptionLink) => (
              <div key={`${link.source_id}:${link.physical}`} className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-muted-foreground">{link.label || link.source_id} ›</span>
                <span className="break-all font-mono">{link.physical}</span>
                <Badge>{link.manual ? "人工关联" : "同名自动对应"}</Badge>
                {link.manual ? (
                  <Button size="sm" variant="ghost" disabled={busy || !selected.id} onClick={() => void run(() => unlink(link.source_id))}>取消关联</Button>
                ) : null}
              </div>
            ))}
            <div className="flex flex-wrap items-end gap-2">
              <Field label="数据源">
                <Select value={sourceId} aria-label="关联到数据源" onChange={(event) => setSourceId(event.target.value)}>
                  {sources.length === 0 ? <option value="">暂无已保存的数据源</option> : null}
                  {sources.map((source) => <option key={source.id} value={source.id}>{source.label || source.id}</option>)}
                </Select>
              </Field>
              <Field label="物理表名">
                <Input
                  value={physical} aria-label="物理表名" list="description-physical-suggestions" placeholder="输入时会从表目录里找"
                  onChange={(event) => setPhysical(event.target.value)}
                />
                <datalist id="description-physical-suggestions">
                  {suggestions.map((name) => <option key={name} value={name} />)}
                </datalist>
              </Field>
              <Button size="sm" disabled={busy || !selected.id || !sourceId || !physical.trim()} onClick={() => void run(link)}>关联</Button>
            </div>
          </div>

          {selected.evidence?.length ? (
            <div className="mt-4 space-y-1 border-t pt-3">
              <div className="text-xs font-medium">出处（{selected.evidence.length} 处）</div>
              {selected.evidence.map((item, index) => (
                <details key={`${item.document_id}:${item.anchor}:${index}`} className="rounded-md border bg-background p-2 text-xs">
                  <summary className="break-all cursor-pointer">
                    <span className="text-muted-foreground">{item.filename} · {anchorLabel(item.anchor)}：</span>{item.quote}
                  </summary>
                  <div className="mt-1 whitespace-pre-wrap break-all text-muted-foreground">
                    {item.context || "原文已不在本机（资料被删除，或是从导出文件导入的），只能看到当时留下的引文。"}
                  </div>
                </details>
              ))}
            </div>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
