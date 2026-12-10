/** 表描述页用到的类型与纯函数。不引入其他模块，单测直接把它转成 JavaScript 执行。 */

export interface DescriptionField {
  name: string;
  meaning: string;
  codes: string;
}

export interface DescriptionContent {
  name: string;
  business_name: string;
  aliases: string[];
  summary: string;
  grain: string;
  caliber: string;
  caveats: string;
  fields: DescriptionField[];
}

export interface DescriptionLink {
  source_id: string;
  physical: string;
  label: string;
  manual: boolean;
}

export interface EvidenceItem {
  document_id: string;
  filename: string;
  anchor: string;
  quote: string;
  context: string;
}

export interface DescriptionItem extends DescriptionContent {
  id: string;
  status: "draft" | "confirmed";
  origin: "model" | "manual";
  version: number;
  updated_at: string;
  evidence_count: number;
  links: DescriptionLink[];
  linked: boolean;
  evidence?: EvidenceItem[];
}

export interface JobDocument {
  document_id: string;
  filename: string;
  status: "pending" | "running" | "done" | "failed" | "missing";
  chunks_done: number;
  chunks_total: number;
  tables: number;
  dropped: Record<string, number>;
  error: string;
}

export interface Job {
  id: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  total: number;
  done: number;
  current: string;
  error: string;
  model: string;
  documents: JobDocument[];
}

export interface DocumentItem {
  id: string;
  filename: string;
  status: "ready" | "organized" | "failed";
  chars: number;
  tables: number;
  notes: string[];
  dropped: Record<string, number>;
  error: string;
  model: string;
}

export interface DescriptionStats {
  documents: { ready: number; organized: number; failed: number };
  tables: { draft: number; confirmed: number };
  fields: number;
  enabled: boolean;
  confirmed_only: boolean;
}

export interface UploadResult {
  filename: string;
  ok: boolean;
  error?: string;
  id?: string;
  duplicate?: boolean;
}

export const JOB_STATUS: Record<string, string> = {
  queued: "排队中", running: "整理中", done: "已完成", failed: "中断", cancelled: "已停止",
};
export const DOCUMENT_STATUS: Record<string, string> = {
  ready: "待整理", organized: "已整理", failed: "整理失败",
};
export const JOB_DOCUMENT_STATUS: Record<string, string> = {
  pending: "未整理", running: "整理中", done: "已整理", failed: "失败", missing: "资料已删除",
};

/** 后端不接收 PDF 与旧版 Word；这里提前说明，最终以后端返回为准。 */
export function fileRejection(filename: string, formats: readonly string[]): string {
  const suffix = `.${(filename.split(".").pop() || "").toLowerCase()}`;
  if (suffix === ".pdf") return "不做 PDF 识别：请另存为 Word（.docx）或文本后再上传。";
  if (suffix === ".doc") return "旧版 Word 请另存为 .docx 后上传。";
  if (formats.length > 0 && !formats.includes(suffix)) return "不支持此格式。";
  return "";
}

export function jobActive(job: Job | null | undefined): boolean {
  return Boolean(job && (job.status === "queued" || job.status === "running"));
}

/** 出处标记（paragraph:12#L3、sheet:字段:row:5）写成人看得懂的文字。 */
export function anchorLabel(anchor: string): string {
  const [head, ...rest] = String(anchor || "").split("#");
  const [kind, ...values] = head.split(":");
  const labels: Record<string, string> = { paragraph: "段", line: "行", row: "行", block: "块", page: "页" };
  const base = kind === "sheet"
    ? `Sheet「${values[0] || ""}」第 ${values[2] || ""} 行`
    : `${labels[kind] || kind} ${values.join(":")}`.trim();
  return rest.length ? `${base}（第 ${rest.map((item) => item.replace(/^L/, "")).join("、")} 行/段）` : base;
}

/** 模型输出里没有采用的部分，写成一句话；全部采用时返回空串。 */
export function droppedText(dropped: Record<string, number> | null | undefined): string {
  if (!dropped) return "";
  const parts: string[] = [];
  if (dropped.bad_name) parts.push(`表名在资料里找不到 ${dropped.bad_name} 张`);
  if (dropped.no_evidence) parts.push(`没有逐字引文 ${dropped.no_evidence} 张`);
  if (dropped.bad_field) parts.push(`字段名对不上 ${dropped.bad_field} 个`);
  if (dropped.bad_quote) parts.push(`引文与原文不一致 ${dropped.bad_quote} 条`);
  return parts.join("；");
}

/** 一批上传的结果：成功几份（其中几份沿用原件）、哪几份没读成功及原因。 */
export function uploadSummary(results: UploadResult[]): string {
  const failed = results.filter((item) => !item.ok);
  const kept = results.filter((item) => item.ok && item.duplicate).length;
  const ok = results.length - failed.length;
  const parts = [`读取成功 ${ok} 份`];
  if (kept) parts[0] += `（其中 ${kept} 份之前已上传，沿用原件）`;
  if (failed.length) {
    parts[0] += `，没有读取成功 ${failed.length} 份`;
    parts.push(...failed.map((item) => `${item.filename}：${item.error || "读取失败"}`));
  }
  const text = parts.join("。") + "。";
  return text.replace(/。+$/, "。");
}

/** 把别名输入框的内容拆成列表：中英文逗号、顿号、换行都算分隔。 */
export function splitAliases(text: string): string[] {
  return [...new Set(text.split(/[，,、\n]/).map((value) => value.trim()).filter(Boolean))];
}

/** 默认在哪个数据源上做人工关联：已经对应上的优先，其次是第一个 MaxCompute 数据源。 */
export function preferredSource(
  sources: ReadonlyArray<{ id: string; dbType: string }>, links: ReadonlyArray<DescriptionLink>,
): string {
  const linked = links.find((link) => sources.some((source) => source.id === link.source_id));
  return (sources.find((source) => source.id === linked?.source_id)
    || sources.find((source) => source.dbType === "maxcompute") || sources[0])?.id || "";
}
