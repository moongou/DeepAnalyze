import { KnowledgeApiError, knowledgeJson } from "./knowledge-api";

const PREFIX = "/v1/table-descriptions";
/** 一批最多上传的文件数；超过时前端自动分批。 */
export const UPLOAD_BATCH = 10;
/** 后端不接收 PDF 与旧版 Word；这里只做即时提示，最终以后端返回为准。 */
export const UNSUPPORTED_HINTS: Record<string, string> = {
  pdf: "不做 PDF 识别：请另存为 Word（.docx）或文本后再上传。",
  doc: "旧版 Word 请另存为 .docx 后上传。",
};

/** 页面热更新后、后端还没重启的这段时间里，这些接口会返回 404；直接说明原因，不显示“Not Found”。 */
async function descriptionJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  try {
    return await knowledgeJson<T>(path, init);
  } catch (error) {
    if (error instanceof KnowledgeApiError && error.status === 404 && path.startsWith(PREFIX)) {
      throw new Error("后端还没有加载「表描述」功能：请先重新启动后端服务，再刷新页面。");
    }
    throw error;
  }
}

export type DescriptionLink = { source_id: string; physical: string; label: string; manual: boolean };
export type DescriptionField = { name: string; meaning: string; codes: string };
export type DescriptionContent = {
  name: string;
  business_name: string;
  aliases: string[];
  summary: string;
  grain: string;
  caliber: string;
  caveats: string;
  fields: DescriptionField[];
};
export type EvidenceItem = { document_id: string; filename: string; anchor: string; quote: string; context: string };
export type VersionItem = {
  version: number;
  status: string;
  origin: string;
  note: string;
  created_at: string;
  content: DescriptionContent;
};
export type TableDescriptionItem = DescriptionContent & {
  id: string;
  norm: string;
  status: "draft" | "confirmed";
  origin: "model" | "manual";
  version: number;
  created_at: string;
  updated_at: string;
  evidence_count: number;
  document_count: number;
  links: DescriptionLink[];
  linked: boolean;
  evidence?: EvidenceItem[];
  versions?: VersionItem[];
};
export type JobDocument = {
  document_id: string;
  filename: string;
  status: "pending" | "running" | "done" | "failed" | "missing";
  chunks_done: number;
  chunks_total: number;
  tables: number;
  dropped: Record<string, number>;
  error: string;
};
export type Job = {
  id: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  total: number;
  done: number;
  current: string;
  error: string;
  model: string;
  created_at: string;
  documents: JobDocument[];
};
export type DocumentItem = {
  id: string;
  filename: string;
  status: "ready" | "organized" | "failed";
  chars: number;
  segments: number;
  tables: number;
  notes: string[];
  dropped: Record<string, number>;
  error: string;
  model: string;
  created_at: string;
  updated_at: string;
};
export type DescriptionStats = {
  documents: { ready: number; organized: number; failed: number };
  tables: { draft: number; confirmed: number };
  fields: number;
  enabled: boolean;
  confirmed_only: boolean;
  full_text_search: boolean;
};
export type StatsResponse = {
  success: boolean;
  stats: DescriptionStats;
  model: string;
  formats: string[];
  limits: { file_bytes: number; text_chars: number; files_per_batch: number; chunk_chars: number };
  job: Job | null;
};
export type UploadResult = {
  filename: string;
  ok: boolean;
  error?: string;
  id?: string;
  duplicate?: boolean;
  chars?: number;
};

export const emptyContent = (): DescriptionContent => ({
  name: "", business_name: "", aliases: [], summary: "", grain: "", caliber: "", caveats: "", fields: [],
});

export const fileError = (file: File, formats: readonly string[]): string => {
  const suffix = `.${(file.name.split(".").pop() || "").toLowerCase()}`;
  if (UNSUPPORTED_HINTS[suffix.slice(1)]) return UNSUPPORTED_HINTS[suffix.slice(1)];
  if (formats.length > 0 && !formats.includes(suffix)) return "不支持此格式。";
  return "";
};

export const jobActive = (job: Job | null | undefined): boolean =>
  Boolean(job && (job.status === "queued" || job.status === "running"));

export const fetchDescriptionStats = (signal?: AbortSignal) =>
  descriptionJson<StatsResponse>(`${PREFIX}/stats`, { signal });

export async function uploadDescriptionFiles(
  files: readonly File[], onBatch?: (done: number, total: number) => void, signal?: AbortSignal,
): Promise<UploadResult[]> {
  const results: UploadResult[] = [];
  for (let start = 0; start < files.length; start += UPLOAD_BATCH) {
    signal?.throwIfAborted();
    const body = new FormData();
    files.slice(start, start + UPLOAD_BATCH).forEach((file) => body.append("files", file, file.name));
    const response = await descriptionJson<{ results: UploadResult[] }>(`${PREFIX}/documents`, { method: "POST", body, signal });
    results.push(...response.results);
    onBatch?.(Math.min(start + UPLOAD_BATCH, files.length), files.length);
  }
  return results;
}

export const pasteDescriptionText = (title: string, text: string) =>
  descriptionJson<{ document: DocumentItem }>(`${PREFIX}/documents/text`, {
    method: "POST", body: JSON.stringify({ title, text }),
  });

export const fetchDescriptionDocuments = (signal?: AbortSignal) =>
  descriptionJson<{ documents: DocumentItem[] }>(`${PREFIX}/documents`, { signal });

export const deleteDescriptionDocument = (id: string) =>
  descriptionJson<{ success: boolean }>(`${PREFIX}/documents/${encodeURIComponent(id)}`, { method: "DELETE" });

export const organizeDescriptions = (documentIds: string[]) =>
  descriptionJson<{ job: Job }>(`${PREFIX}/organize`, {
    method: "POST", body: JSON.stringify({ document_ids: documentIds }),
  });

export const fetchDescriptionJob = (id: string) =>
  descriptionJson<{ job: Job }>(`${PREFIX}/jobs/${encodeURIComponent(id)}`);

export const cancelDescriptionJob = (id: string) =>
  descriptionJson<{ job: Job }>(`${PREFIX}/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" });

export type ListParams = { q?: string; status?: string; link?: string; offset?: number; limit?: number };
export const listTableDescriptions = (params: ListParams, signal?: AbortSignal) => {
  const search = new URLSearchParams();
  if (params.q) search.set("q", params.q);
  if (params.status) search.set("status", params.status);
  if (params.link) search.set("link", params.link);
  search.set("offset", String(params.offset || 0));
  search.set("limit", String(params.limit || 50));
  return descriptionJson<{ total: number; items: TableDescriptionItem[]; offset: number; limit: number }>(
    `${PREFIX}/tables?${search.toString()}`, { signal },
  );
};

export const fetchTableDescription = (id: string, signal?: AbortSignal) =>
  descriptionJson<{ table: TableDescriptionItem }>(`${PREFIX}/tables/${encodeURIComponent(id)}`, { signal });

export const saveTableDescription = (id: string | null, content: DescriptionContent) =>
  descriptionJson<{ table: TableDescriptionItem }>(id ? `${PREFIX}/tables/${encodeURIComponent(id)}` : `${PREFIX}/tables`, {
    method: id ? "PATCH" : "POST", body: JSON.stringify(content),
  });

export const deleteTableDescription = (id: string) =>
  descriptionJson<{ success: boolean }>(`${PREFIX}/tables/${encodeURIComponent(id)}`, { method: "DELETE" });

export const setTableDescriptionStatus = (id: string, status: "draft" | "confirmed") =>
  descriptionJson<{ table: TableDescriptionItem }>(`${PREFIX}/tables/${encodeURIComponent(id)}/status`, {
    method: "POST", body: JSON.stringify({ status }),
  });

export const linkTableDescription = (id: string, sourceId: string, physical: string) =>
  descriptionJson<{ bindings: unknown }>(`${PREFIX}/tables/${encodeURIComponent(id)}/link`, {
    method: "POST", body: JSON.stringify({ source_id: sourceId, physical }),
  });

export const unlinkTableDescription = (id: string, sourceId: string) =>
  descriptionJson<{ bindings: unknown }>(`${PREFIX}/tables/${encodeURIComponent(id)}/unlink`, {
    method: "POST", body: JSON.stringify({ source_id: sourceId }),
  });

export const restoreTableDescription = (id: string, version: number) =>
  descriptionJson<{ table: TableDescriptionItem }>(`${PREFIX}/tables/${encodeURIComponent(id)}/restore`, {
    method: "POST", body: JSON.stringify({ version }),
  });

export const saveDescriptionSettings = (enabled: boolean, confirmedOnly: boolean) =>
  descriptionJson<{ success: boolean }>(`${PREFIX}/settings`, {
    method: "POST", body: JSON.stringify({ enabled, confirmed_only: confirmedOnly }),
  });

export const exportDescriptions = () => descriptionJson<{ export: unknown }>(`${PREFIX}/export`);

export const importDescriptions = (payload: unknown) =>
  descriptionJson<{ result: { created: number; updated: number; skipped: number } }>(`${PREFIX}/import`, {
    method: "POST", body: JSON.stringify(payload),
  });

/** 手动关联时按表名找已保存数据源里的物理表；只读表目录，不取业务数据。没有表目录的数据源返回原因，由页面提示直接填写全名。 */
export const searchPhysicalTables = async (sourceId: string, query: string, limit = 10): Promise<{ names: string[]; error: string }> => {
  const response = await knowledgeJson<{ ok: boolean; error?: string; items?: { name: string }[] }>("/v1/table-catalog/search", {
    method: "POST", body: JSON.stringify({ source_id: sourceId, query: query.trim() || "*", limit, expand: "0" }),
  });
  if (!response.ok) return { names: [], error: response.error || "这个数据源没有表目录。" };
  return { names: (response.items || []).map((item) => item.name), error: "" };
};
