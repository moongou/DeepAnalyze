import { z } from "zod";
import { buildApiUrl } from "@/lib/config";
import type { ModelProviderConfig } from "@/lib/config";

export const KNOWLEDGE_PAGE_SIZE = 20;
export const KNOWLEDGE_SEARCH_SCOPES = ["all", "table", "field", "meaning", "definition", "rule"] as const;
export type KnowledgeSearchScope = (typeof KNOWLEDGE_SEARCH_SCOPES)[number];
export const MAX_FILE_BYTES = 32 * 1024 * 1024;
export const MAX_BATCH_BYTES = 48 * 1024 * 1024;
export const MAX_BATCH_FILES = 20;
export const MAX_RESTORE_BYTES = 2 * 1024 * 1024 * 1024;
export const RECENT_RESULT_LIMIT = 12;
export const KNOWLEDGE_ACCEPT = ".xlsx,.xls,.et,.csv,.docx,.doc,.txt,.md,.json";
const PREFIX = "/v1/business-knowledge";
const count = z.number().int().nonnegative();
const importStatus = z.enum(["imported", "updated", "unchanged", "failed", "needs_conversion"]);
const documentStatus = z.enum(["ready", "failed", "needs_conversion"]);
const retainedPreviousVersion = z.union([z.boolean(), z.literal(0), z.literal(1)])
  .transform((value): boolean => value === true || value === 1);
const statsSchema = z.object({
  documents: count, ready_documents: count, failed_documents: count, entries: count,
  tables: count, fields: count, rules: count, enabled: z.boolean(),
  namespaces: z.array(z.string()), fts_available: z.boolean(), parser_version: z.string(),
});
const documentSchema = z.object({
  id: count, source_path: z.string(), namespace: z.string(), status: documentStatus,
  entry_count: count, warnings: z.array(z.string()), error: z.string(), updated_at: z.string(), revision: count,
});
const hitSchema = z.object({
  id: count, document_id: count, namespace: z.string(), source_path: z.string(), kind: z.string(),
  title: z.string(), text: z.string(), table_name: z.string(), field_name: z.string(), data_type: z.string(),
  description: z.string(), code_values: z.string(), sheet_name: z.string(), row_number: count, confidence: z.string(),
  document_status: documentStatus.optional(), document_revision: count.optional(), retained_previous_version: retainedPreviousVersion.optional(),
  table_field_total: count.optional(),
});
const importResultSchema = z.object({
  source_path: z.string(), namespace: z.string(), status: importStatus, document_id: count.nullable(),
  entry_count: count, warnings: z.array(z.string()), error: z.string(),
});
const statsResponse = z.object({ success: z.literal(true), stats: statsSchema });
const documentsResponse = z.object({ success: z.literal(true), documents: z.array(documentSchema).max(100), total: count });
const searchResponse = z.object({ success: z.literal(true), results: z.array(hitSchema).max(50) });
const tableOptionSchema = z.object({
  id: z.string().min(1).max(300), table_name: z.string(), schema: z.string(), display_name: z.string(),
  comment: z.string(), match_sources: z.array(z.string()).max(4),
});
const previewCellSchema = z.union([z.string(), z.number(), z.boolean(), z.null()]);
const tablePreviewSchema = z.object({
  source_id: z.string(), source_label: z.string(), table_id: z.string(), display_name: z.string(),
  columns: z.array(z.string()).max(128), rows: z.array(z.record(z.string(), previewCellSchema)).max(10),
  row_limit: z.literal(10),
});
const tableOptionsResponse = z.object({ success: z.literal(true), tables: z.array(tableOptionSchema).max(20) });
const tablePreviewResponse = z.object({ success: z.literal(true), preview: tablePreviewSchema });
const tableCandidateSchema = z.object({ table_name: z.string().min(1), field_total: count });
const tableStructureSchema = z.object({ table_name: z.string().min(1), field_total: count, fields: z.array(hitSchema) });
const tableRecordPreviewCurrentResponse = z.object({
  success: z.literal(true), table_total: count, offset: count, limit: z.literal(10), tables: z.array(tableCandidateSchema).max(10),
});
const tableRecordPreviewLegacyResponse = z.object({
  success: z.literal(true), total: count, table_count: count,
  tables: z.array(tableStructureSchema.extend({ truncated: z.boolean() })).max(20),
});
const tableRecordPreviewOriginalResponse = z.object({
  success: z.literal(true), total: count, records: z.array(hitSchema).max(10),
});
type TableRecordPreviewResponse = Readonly<{
  success: true; table_total: number; offset: number; limit: 10;
  tables: readonly { table_name: string; field_total: number }[];
  legacy_structures: readonly z.infer<typeof tableStructureSchema>[];
}>;
const tableRecordPreviewResponse = z.union([
  tableRecordPreviewCurrentResponse, tableRecordPreviewLegacyResponse, tableRecordPreviewOriginalResponse,
]).transform((value): TableRecordPreviewResponse => {
  if ("table_total" in value) return {
    success: true, table_total: value.table_total, offset: value.offset, limit: value.limit, tables: value.tables, legacy_structures: [],
  };
  if ("table_count" in value) return {
    success: true, table_total: value.table_count, offset: 0, limit: 10,
    tables: value.tables.slice(0, 10).map((table) => ({ table_name: table.table_name, field_total: table.field_total })),
    legacy_structures: value.tables,
  };
  const grouped = value.records.reduce<Record<string, z.infer<typeof tableStructureSchema>>>((tables, record) => {
    const current = tables[record.table_name];
    const fields = current ? [...current.fields, record] : [record];
    return { ...tables, [record.table_name]: { table_name: record.table_name, field_total: fields.length, fields } };
  }, {});
  const structures = Object.values(grouped);
  return {
    success: true, table_total: structures.length, offset: 0, limit: 10,
    tables: structures.map((table) => ({ table_name: table.table_name, field_total: table.field_total })), legacy_structures: structures,
  };
});
const tableStructureResponse = z.object({ success: z.literal(true), structure: tableStructureSchema });
const reconciliationFindingSchema = z.object({
  id: z.string().min(1).max(160), category: z.string().min(1).max(80), severity: z.enum(["error", "warning", "info"]),
  table_name: z.string().max(300), field_name: z.string().max(300), detail: z.string().max(2000),
  action: z.enum(["", "append_observation"]), observation: z.record(z.unknown()),
});
const reconciliationReportSchema = z.object({
  id: z.string().regex(/^[0-9a-f]{32}$/), source_id: z.string().min(1).max(200), source_label: z.string().max(300),
  created_at: z.string(), status: z.enum(["pending", "applied"]), applied_at: z.string(), applied_document_id: count.nullable(),
  scope: z.object({ tables_available: count, tables_examined: count, table_limit: count, truncated: z.boolean() }),
  summary: z.object({ findings: count, applyable: count, error: count, warning: count, info: count }),
  findings: z.array(reconciliationFindingSchema).max(20000),
});
const reconciliationRunResponse = z.object({ success: z.literal(true), report: reconciliationReportSchema });
const reconciliationApplyResponse = z.object({ success: z.literal(true), result: z.object({
  id: z.string().regex(/^[0-9a-f]{32}$/), status: z.literal("applied"), applied: count, document_id: count.nullable(),
}) });
const databaseFullSyncSchema = z.object({
  source_id: z.string().min(1).max(200), source_label: z.string().min(1).max(300),
  tables_available: count, tables_synced: count, fields_synced: count, sampled_tables: count, empty_tables: count,
  failed_tables: count, failed_table_examples: z.array(z.string().max(300)).max(50), sample_row_limit: z.number().int().min(1).max(10),
  document_id: count, complete: z.boolean(),
});
const databaseFullSyncResponse = z.object({ success: z.literal(true), sync: databaseFullSyncSchema });
const importResponse = z.object({ success: z.literal(true), results: z.array(importResultSchema).max(MAX_BATCH_FILES) });
const successResponse = z.object({ success: z.literal(true) });
const restoreResponse = z.object({ success: z.literal(true), restore: z.object({
  overwritten: count, appended: count, settings_restored: z.boolean(),
}) });

export type KnowledgeStats = z.infer<typeof statsSchema>;
export type KnowledgeDocument = z.infer<typeof documentSchema>;
export type KnowledgeHit = z.infer<typeof hitSchema>;
export type KnowledgeTableOption = z.infer<typeof tableOptionSchema>;
export type KnowledgeTablePreview = z.infer<typeof tablePreviewSchema>;
export type KnowledgeTableRecordPreview = z.infer<typeof tableRecordPreviewResponse>;
export type KnowledgeTableCandidate = z.infer<typeof tableCandidateSchema>;
export type KnowledgeTableStructure = z.infer<typeof tableStructureSchema>;
export type DatabaseReconciliationFinding = z.infer<typeof reconciliationFindingSchema>;
export type DatabaseReconciliationReport = z.infer<typeof reconciliationReportSchema>;
export type DatabaseFullSync = z.infer<typeof databaseFullSyncSchema>;
export type ImportResult = z.infer<typeof importResultSchema>;
export type ImportSummary = Readonly<Record<ImportResult["status"], number>>;
export type ImportProgress = Readonly<{
  phase: "running" | "waiting" | "stopping" | "completed" | "stopped" | "failed";
  total: number; processed: number; recent: readonly ImportResult[]; summary: ImportSummary;
  error?: string; waitingSeconds?: number;
}>;
export type RestoreSummary = z.infer<typeof restoreResponse>["restore"];
export type KnowledgeCommand = Readonly<
  { type: "settings"; enabled: boolean } | { type: "delete"; id: number } |
  { type: "export" } | { type: "restore"; file: File }
>;
type RequestOptions = { method?: string; body?: BodyInit; json?: boolean; signal: AbortSignal };

export class KnowledgeApiError extends Error {
  constructor(message: string, readonly status = 0, readonly retryAfter = 1) { super(message); }
}

export function knowledgeError(error: unknown): string {
  return error instanceof KnowledgeApiError ? error.message : "无法连接知识库，请检查本机服务后重试。";
}

async function authenticatedFetch(path: string, token: string, options: RequestOptions): Promise<Response> {
  if (!token) throw new KnowledgeApiError("请先登录后再访问业务知识库。", 401);
  const response = await fetch(buildApiUrl(PREFIX + path), {
    method: options.method || "GET", body: options.body, signal: options.signal, cache: "no-store",
    headers: { Authorization: `Bearer ${token}`, ...(options.json ? { "Content-Type": "application/json" } : {}) },
  });
  if (response.ok) return response;
  const payload = await response.json().catch(() => null);
  const detail = typeof payload?.detail === "string" ? payload.detail.slice(0, 400) : "知识库请求失败，请稍后重试。";
  const retry = Number(response.headers.get("retry-after"));
  throw new KnowledgeApiError(response.status === 401 ? "登录已失效，请重新登录。" : detail,
    response.status, Number.isFinite(retry) && retry > 0 ? Math.min(retry, 120) : 1);
}

async function request<T extends z.ZodTypeAny>(path: string, token: string, options: RequestOptions, schema: T): Promise<z.output<T>> {
  const response = await authenticatedFetch(path, token, options);
  const parsed = schema.safeParse(await response.json().catch(() => null));
  if (!parsed.success) throw new KnowledgeApiError("知识库返回的数据格式不正确，请检查前后端服务版本。", 502);
  return parsed.data as z.output<T>;
}

export const getKnowledgeStats = (token: string, signal: AbortSignal) => request("/stats", token, { signal }, statsResponse);

export function getKnowledgeDocuments(token: string, signal: AbortSignal, page: number, namespace: string) {
  const query = new URLSearchParams({ limit: String(KNOWLEDGE_PAGE_SIZE), offset: String(page * KNOWLEDGE_PAGE_SIZE) });
  if (namespace) query.set("namespace", namespace);
  return request("/documents?" + query, token, { signal }, documentsResponse);
}

export function searchKnowledge(token: string, signal: AbortSignal, query: string, namespace: string, scope: KnowledgeSearchScope) {
  const parameters = new URLSearchParams({ q: query, limit: "50" });
  if (namespace) parameters.set("namespace", namespace);
  parameters.set("scope", scope);
  return request("/search?" + parameters, token, { signal }, searchResponse);
}

export function previewKnowledgeTableRecords(token: string, signal: AbortSignal, query: string, offset: number) {
  return request("/table-record-preview?" + new URLSearchParams({ q: query, offset: String(offset) }), token, { signal }, tableRecordPreviewResponse);
}

export function previewKnowledgeTableStructure(token: string, signal: AbortSignal, tableName: string) {
  return request("/table-record-preview/structure?" + new URLSearchParams({ table_name: tableName }), token, { signal }, tableStructureResponse);
}

export function findKnowledgeTables(token: string, signal: AbortSignal, sourceId: string, query: string) {
  const parameters = new URLSearchParams({ source_id: sourceId, q: query });
  return request("/table-options?" + parameters, token, { signal }, tableOptionsResponse);
}

export function previewKnowledgeTable(token: string, signal: AbortSignal, sourceId: string, tableId: string) {
  const parameters = new URLSearchParams({ source_id: sourceId, table_id: tableId });
  return request("/table-preview?" + parameters, token, { signal }, tablePreviewResponse);
}

export function createDatabaseReconciliation(token: string, signal: AbortSignal, sourceId: string, sampleRows: number) {
  return request("/reconciliation/runs", token, {
    signal, method: "POST", json: true, body: JSON.stringify({ source_id: sourceId, sample_rows: sampleRows }),
  }, reconciliationRunResponse);
}

export function fullSyncDatabaseKnowledge(token: string, signal: AbortSignal, sourceId: string, sampleRows: number) {
  return request("/reconciliation/full-sync", token, {
    signal, method: "POST", json: true, body: JSON.stringify({ source_id: sourceId, sample_rows: sampleRows }),
  }, databaseFullSyncResponse);
}

export function applyDatabaseReconciliation(token: string, signal: AbortSignal, runId: string, findingIds: readonly string[]) {
  return request("/reconciliation/runs/" + encodeURIComponent(runId) + "/apply", token, {
    signal, method: "POST", json: true, body: JSON.stringify({ finding_ids: findingIds }),
  }, reconciliationApplyResponse);
}

async function exportKnowledge(token: string, signal: AbortSignal) {
  const response = await authenticatedFetch("/export", token, { signal });
  if (!/gzip|sqlite|octet-stream/.test(response.headers.get("content-type") || "")) {
    throw new KnowledgeApiError("导出文件格式不正确，请稍后重试。", 502);
  }
  const blob = await response.blob();
  if (signal.aborted) return;
  const url = URL.createObjectURL(blob), link = document.createElement("a");
  link.href = url;
  link.download = "business-knowledge.sqlite3.gz";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function restoreKnowledge(token: string, signal: AbortSignal, file: File): Promise<RestoreSummary> {
  const filename = file.name.toLowerCase();
  if (!filename.endsWith(".sqlite3") && !filename.endsWith(".sqlite3.gz")) throw new KnowledgeApiError("请选择导出的 SQLite 或压缩 SQLite 备份文件。", 422);
  if (file.size === 0 || file.size > MAX_RESTORE_BYTES) throw new KnowledgeApiError("备份文件必须大于 0 且不超过 2 GiB。", 413);
  const body = new FormData();
  body.append("backup", file, file.name);
  const response = await request("/restore", token, { signal, method: "POST", body }, restoreResponse);
  return response.restore;
}

export async function executeKnowledgeCommand(token: string, signal: AbortSignal, command: KnowledgeCommand) {
  if (command.type === "export") return exportKnowledge(token, signal);
  if (command.type === "restore") return restoreKnowledge(token, signal, command.file);
  if (command.type === "delete") return request(`/documents/${command.id}`, token, { signal, method: "DELETE" }, successResponse);
  return request("/settings", token, { signal, method: "POST", json: true, body: JSON.stringify({ enabled: command.enabled }) }, successResponse);
}

export function namespaceError(value: string): string {
  return !value.trim() || value.length > 100 || /[\x00-\x1f\x7f]/.test(value) ? "知识域不能为空，最多 100 个字符，且不能含控制字符。" : "";
}

export function sourcePath(file: File): string {
  return (file.webkitRelativePath || file.name).replace(/\\/g, "/");
}

function fileError(file: File): string {
  if (file.size > MAX_FILE_BYTES) return "文件超过 32 MiB，请拆分后重试。";
  if (file.size === 0) return "文件为空，请检查后重试。";
  if (!KNOWLEDGE_ACCEPT.split(",").some((extension) => file.name.toLowerCase().endsWith(extension))) return "文件格式不受支持，请转换为表格、Word 或文本文件。";
  const path = sourcePath(file);
  return path.length > 2048 || /^\//.test(path) || /[:\x00-\x1f\x7f]/.test(path) || path.split("/").some((part) => part === "." || part === "..")
    ? "文件来源路径无效，请选择安全的相对目录。" : "";
}

export function* knowledgeBatches<T extends { readonly size: number }>(files: readonly T[]): Generator<readonly T[]> {
  let batch: readonly T[] = [], bytes = 0;
  for (const file of files) {
    if (batch.length && (batch.length >= MAX_BATCH_FILES || bytes + file.size > MAX_BATCH_BYTES)) {
      yield batch;
      batch = [];
      bytes = 0;
    }
    batch = [...batch, file];
    bytes += file.size;
  }
  if (batch.length) yield batch;
}

function failedFile(file: File, namespace: string, error: string): ImportResult {
  return { source_path: sourcePath(file), namespace, status: "failed", document_id: null, entry_count: 0, warnings: [], error };
}

function advance(progress: ImportProgress, results: readonly ImportResult[]): ImportProgress {
  const summary = results.reduce<ImportSummary>((counts, result) => ({ ...counts, [result.status]: counts[result.status] + 1 }), progress.summary);
  return { ...progress, processed: progress.processed + results.length, summary,
    recent: [...progress.recent, ...results].slice(-RECENT_RESULT_LIMIT) };
}

function retryDelay(seconds: number, signals: readonly AbortSignal[]): Promise<void> {
  return new Promise((resolve, reject) => {
    const cleanup = () => signals.forEach((signal) => signal.removeEventListener("abort", aborted));
    const timer = window.setTimeout(() => { cleanup(); resolve(); }, seconds * 1000);
    const aborted = () => { window.clearTimeout(timer); cleanup(); reject(new DOMException("Aborted", "AbortError")); };
    signals.forEach((signal) => signal.addEventListener("abort", aborted, { once: true }));
    if (signals.some((signal) => signal.aborted)) aborted();
  });
}

async function uploadBatch(files: readonly File[], namespace: string, modelProvider: ModelProviderConfig,
  token: string, signal: AbortSignal, stop: AbortSignal, waiting: (seconds: number) => void) {
  const body = new FormData();
  files.forEach((file) => body.append("files", file, file.name));
  body.append("relative_paths", JSON.stringify(files.map(sourcePath)));
  body.append("namespace", namespace);
  body.append("understanding", "auto");
  body.append("model_provider", JSON.stringify(modelProvider));
  for (let retry = 0; ; retry += 1) {
    try {
      const response = await request("/import", token, { signal, method: "POST", body }, importResponse);
      if (response.results.length !== files.length) throw new KnowledgeApiError("本批返回结果不完整，请重新选择这些文件重试。", 502);
      return response.results;
    } catch (error) {
      if (!(error instanceof KnowledgeApiError) || error.status !== 429 || retry >= 3) throw error;
      waiting(error.retryAfter);
      await retryDelay(error.retryAfter, [signal, stop]);
    }
  }
}

export async function importKnowledgeFiles(files: readonly File[], namespace: string, modelProvider: ModelProviderConfig,
  token: string, signal: AbortSignal,
  stop: AbortSignal, report: (progress: ImportProgress) => void): Promise<void> {
  const invalid = files.filter((file) => fileError(file)).map((file) => failedFile(file, namespace, fileError(file)));
  const valid = files.filter((file) => !fileError(file));
  let progress: ImportProgress = advance({ phase: "running", total: files.length, processed: 0, recent: [],
    summary: { imported: 0, updated: 0, unchanged: 0, failed: 0, needs_conversion: 0 } }, invalid);
  report(progress);
  for (const batch of knowledgeBatches(valid)) {
    if (signal.aborted) return;
    if (stop.aborted) break;
    try {
      const results = await uploadBatch(batch, namespace, modelProvider, token, signal, stop,
        (seconds) => report({ ...progress, phase: "waiting", waitingSeconds: seconds }));
      progress = { ...advance(progress, results), phase: "running" };
      report(progress);
    } catch (error) {
      if (signal.aborted) return;
      if (stop.aborted && error instanceof DOMException && error.name === "AbortError") break;
      const message = knowledgeError(error) + " 请重新选择同一批文件重试，已成功部分会自动跳过。";
      report({ ...advance(progress, batch.map((file) => failedFile(file, namespace, message))), phase: "failed", error: message });
      return;
    }
  }
  if (!signal.aborted) report({ ...progress, phase: stop.aborted && progress.processed < progress.total ? "stopped" : "completed" });
}
