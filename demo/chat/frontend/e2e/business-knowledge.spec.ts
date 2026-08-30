import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import ts from "typescript";
import { knowledgeBatches, MAX_BATCH_BYTES } from "../lib/businessKnowledge";

const CSV = Buffer.from("表名,字段名,字段含义\nTRADE,TRADE_ID,贸易编号\n");
const PREFIX = "/v1/business-knowledge";
const knowledgeDocument = (source: string, id = 1, namespace = "海关", status = "ready") => ({
  id, source_path: source, namespace, status, entry_count: status === "ready" ? 2 : 0,
  warnings: [], error: status === "ready" ? "" : "本机 ET 自动转换失败，请保留样本并联系管理员。",
  updated_at: "2026-08-28T01:00:00+00:00", revision: 1,
});
type Document = ReturnType<typeof knowledgeDocument>;
type ImportCall = { paths: string[]; namespace: string; authorization: string; body: string };
type MockState = { documents: Document[]; enabled: boolean; calls: ImportCall[]; restoreTokens: string[]; statsFail: boolean; offsets: number[] };
type MockOptions = { documents?: Document[]; statsFail?: boolean; gate?: () => Promise<void>; statsGate?: (token: string) => Promise<void> };

const hit = {
  id: 1, document_id: 1, namespace: "海关", source_path: "资料/海关.xlsx", kind: "field",
  title: "TRADE.TRADE_ID", text: "<img src=x onerror=alert(1)> 原文摘录", table_name: "TRADE",
  field_name: "TRADE_ID", data_type: "VARCHAR(18)", description: "贸易编号", code_values: "001=一般贸易",
  sheet_name: "字段说明", row_number: 7, confidence: "inferred",
  document_status: "failed", document_revision: 1, retained_previous_version: 1,
};
const tableRecordHit = { ...hit, id: 2, table_name: "报关单表" };
const reconciliationReport = {
  id: "0123456789abcdef0123456789abcdef", source_id: "customs", source_label: "海关业务库",
  created_at: "2026-08-29T01:00:00+00:00", status: "pending", applied_at: "", applied_document_id: null,
  scope: { tables_available: 1, tables_examined: 1, table_limit: 50, truncated: false },
  summary: { findings: 2, applyable: 1, error: 0, warning: 1, info: 0 },
  findings: [
    { id: "data_type_mismatch:one", category: "data_type_mismatch", severity: "warning", table_name: "CUSTOMS_DECL", field_name: "DECL_ID",
      detail: "离线知识库记录的数据类型与当前数据库元数据不一致。", action: "append_observation", observation: {} },
    { id: "knowledge_field_not_found:two", category: "knowledge_field_not_found", severity: "warning", table_name: "CUSTOMS_DECL", field_name: "OLD_FIELD",
      detail: "离线知识库字段需人工核对。", action: "", observation: {} },
  ],
};
const fullSync = {
  source_id: "customs", source_label: "海关业务库", tables_available: 12000, tables_synced: 12000,
  fields_synced: 860000, sampled_tables: 11980, empty_tables: 20, failed_tables: 0,
  failed_table_examples: [], sample_row_limit: 1, document_id: 9, complete: true,
};

function multipart(route: Route): ImportCall {
  const body = route.request().postDataBuffer()!.toString("utf-8");
  const field = (name: string) => body.split(`name="${name}"\r\n\r\n`)[1]?.split("\r\n")[0] || "";
  return { paths: JSON.parse(field("relative_paths")), namespace: field("namespace"),
    authorization: route.request().headers().authorization, body };
}

async function importResponse(route: Route, state: MockState, options: MockOptions): Promise<MockState> {
  const call = multipart(route);
  await options.gate?.();
  const results = call.paths.map((path, index) => {
    const old = state.documents.find((item) => item.source_path === path && item.namespace === call.namespace);
    const status = /\.(et|doc)$/.test(path) ? "needs_conversion" : old?.status === "ready" ? "unchanged" : "imported";
    return { source_path: path, namespace: call.namespace, status, document_id: old?.id || state.documents.length + index + 1,
      entry_count: status === "needs_conversion" ? 0 : 2, warnings: [],
      error: status === "needs_conversion" ? "本机 ET 自动转换失败，请保留样本并联系管理员。" : "" };
  });
  const documents = [...state.documents.filter((item) => !call.paths.includes(item.source_path)),
    ...results.map((item) => knowledgeDocument(item.source_path, item.document_id, item.namespace, item.status === "needs_conversion" ? item.status : "ready"))];
  const summary = Object.fromEntries(["imported", "updated", "unchanged", "failed", "needs_conversion"].map((status) => [status, results.filter((item) => item.status === status).length]));
  await route.fulfill({ json: { success: true, results, summary: { total: results.length, ...summary } } });
  return { ...state, documents, calls: [...state.calls, call] };
}

async function mockKnowledge(page: Page, options: MockOptions = {}) {
  let state: MockState = { documents: options.documents || [], enabled: true, calls: [], restoreTokens: [], statsFail: Boolean(options.statsFail), offsets: [] };
  await page.addInitScript(() => localStorage.setItem("deepanalyze.authToken", "alice-token"));
  await page.route("**/v1/business-knowledge/**", async (route) => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname.slice(PREFIX.length);
    const token = request.headers().authorization || "";
    const documents = token === "Bearer bob-token" ? [] : state.documents;
    if (path === "/import") { state = await importResponse(route, state, options); return; }
    if (path === "/stats") {
      await options.statsGate?.(token);
      if (state.statsFail) { await route.fulfill({ status: 503, json: { detail: "知识库暂时无法访问，请稍后重试。" } }); return; }
      const ready = documents.filter((item) => item.status === "ready").length;
      await route.fulfill({ json: { success: true, stats: { documents: documents.length, ready_documents: ready,
        failed_documents: documents.length - ready, entries: ready * 2, tables: ready, fields: ready * 2, rules: 0,
        enabled: state.enabled, namespaces: [...new Set(documents.map((item) => item.namespace))], fts_available: true, parser_version: "1" } } });
    } else if (path === "/documents") {
      const offset = Number(url.searchParams.get("offset") || 0), limit = Number(url.searchParams.get("limit") || 20);
      state = { ...state, offsets: [...state.offsets, offset] };
      await route.fulfill({ json: { success: true, documents: documents.slice(offset, offset + limit), total: documents.length } });
    } else if (path === "/settings") {
      state = { ...state, enabled: request.postDataJSON().enabled };
      await route.fulfill({ json: { success: true, enabled: state.enabled } });
    } else if (path === "/search") {
      await route.fulfill({ json: { success: true, results: documents.length ? [hit] : [] } });
    } else if (path === "/table-record-preview") {
      await route.fulfill({ json: { success: true, table_total: documents.length ? 1 : 0, offset: 0, limit: 10,
        tables: documents.length ? [{ table_name: "报关单表", field_total: 1 }] : [] } });
    } else if (path === "/table-record-preview/structure") {
      await route.fulfill({ json: { success: true, structure: { table_name: "报关单表", field_total: 1, fields: [tableRecordHit] } } });
    } else if (path === "/table-options") {
      await route.fulfill({ json: { success: true, tables: [{
        id: "CUSTOMS_DECL", table_name: "CUSTOMS_DECL", schema: "", display_name: "CUSTOMS_DECL",
        comment: "报关单表头", match_sources: ["离线业务知识"],
      }] } });
    } else if (path === "/table-preview") {
      await route.fulfill({ json: { success: true, preview: {
        source_id: "customs", source_label: "海关业务库", table_id: "CUSTOMS_DECL", display_name: "CUSTOMS_DECL",
        columns: ["DECL_ID", "TRADE_MODE"], rows: [{ DECL_ID: "001", TRADE_MODE: "0110" }, { DECL_ID: "002", TRADE_MODE: "0214" }], row_limit: 10,
      } } });
    } else if (path === "/reconciliation/runs" && request.method() === "POST") {
      await route.fulfill({ json: { success: true, report: reconciliationReport } });
    } else if (path === "/reconciliation/full-sync" && request.method() === "POST") {
      await route.fulfill({ json: { success: true, sync: fullSync } });
    } else if (/^\/reconciliation\/runs\/[0-9a-f]{32}\/apply$/.test(path) && request.method() === "POST") {
      await route.fulfill({ json: { success: true, result: {
        id: reconciliationReport.id, status: "applied", applied: 1, document_id: 2,
      } } });
    } else if (path.startsWith("/documents/") && request.method() === "DELETE") {
      state = { ...state, documents: documents.filter((item) => item.id !== Number(path.split("/").pop())) };
      await route.fulfill({ json: { success: true } });
    } else if (path === "/export") {
      await route.fulfill({ body: Buffer.from("SQLite format 3\0"), contentType: "application/vnd.sqlite3" });
    } else if (path === "/restore") {
      state = { ...state, restoreTokens: [...state.restoreTokens, token] };
      await route.fulfill({ json: { success: true, restore: { overwritten: 1, appended: 2, settings_restored: false } } });
    } else { await route.abort(); }
  });
  return { state: () => state, recover: () => { state = { ...state, statsFail: false }; } };
}

async function open(page: Page) {
  if (process.env.KNOWLEDGE_DEBUG) {
    const session = await page.context().newCDPSession(page);
    await session.send("Debugger.enable");
    session.on("Debugger.scriptFailedToParse", async (event) => {
      const source = await session.send("Debugger.getScriptSource", { scriptId: event.scriptId });
      await test.info().attach(`failed-script-${event.scriptId}`, { body: JSON.stringify({ event, ...source }), contentType: "application/json" });
    });
    session.on("Runtime.exceptionThrown", async (event) => {
      await test.info().attach("runtime-exception", { body: JSON.stringify(event), contentType: "application/json" });
    });
    await session.send("Runtime.enable");
  }
  await page.goto("/e2e/business-knowledge");
  await expect(page.getByRole("heading", { name: "离线业务知识库", exact: true })).toBeVisible();
}

type JsxElement = ts.JsxElement | ts.JsxSelfClosingElement;

function jsxElements(root: ts.Node, name: string): JsxElement[] {
  const opening = ts.isJsxElement(root) ? root.openingElement : ts.isJsxSelfClosingElement(root) ? root : null;
  const matches = opening?.tagName.getText() === name ? [root as JsxElement] : [];
  return [...matches, ...root.getChildren().flatMap((child) => jsxElements(child, name))];
}

function jsxProps(element: JsxElement): Record<string, string | undefined> {
  const opening = ts.isJsxElement(element) ? element.openingElement : element;
  return Object.fromEntries(opening.attributes.properties.filter(ts.isJsxAttribute).map((attribute) => {
    const value = attribute.initializer;
    return [attribute.name.getText(), value && ts.isJsxExpression(value) ? value.expression?.getText() : value?.getText().slice(1, -1)];
  }));
}

test("real system settings keeps the original dictionary panel and all of its actions", async () => {
  const file = path.resolve(__dirname, "../components/dialogs/SystemSettingsDialog.tsx");
  const source = ts.createSourceFile(file, await readFile(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const dictionary = jsxElements(source, "TabsContent").find((element) => jsxProps(element).value === "dictionary");
  expect(dictionary).toBeDefined();
  const contents = jsxElements(dictionary!, "TabsContent");
  const offline = contents.find((element) => jsxProps(element).value === "offline");
  const confirmed = contents.find((element) => jsxProps(element).value === "confirmed");
  expect(offline).toBeDefined();
  expect(confirmed).toBeDefined();
  expect(jsxProps(jsxElements(offline!, "BusinessKnowledgePanel")[0])).toEqual({
    currentUser: "currentUser", modelProvider: "modelRoleStates.parsing.config",
  });
  const database = jsxElements(source, "TabsContent").find((element) => jsxProps(element).value === "database");
  expect(jsxProps(jsxElements(database!, "DatabaseTablePreview")[0])).toEqual({
    sources: "savedDbConnections.map((connection) => ({ id: connection.id, label: connection.label }))",
  });
  expect(jsxProps(jsxElements(database!, "DatabaseKnowledgeReconciliation")[0])).toEqual({
    sources: "savedDbConnections.map((connection) => ({ id: connection.id, label: connection.label }))",
  });
  expect(jsxProps(jsxElements(confirmed!, "DataDictionarySettingsPanel")[0])).toEqual({
    entries: "dataDictionaryEntries", total: "dataDictionaryTotal", isLoading: "isLoadingDataDictionary",
    isDeleting: "isDeletingDataDictionary", isImporting: "isImportingDataDictionary",
    onRefresh: "handleRefreshDataDictionary", onDelete: "handleDeleteDataDictionaryEntries",
    onSaveUnderstanding: "handleSaveDataDictionaryEntry", onImportFile: "handleImportDataDictionaryFile",
  });
  expect(jsxElements(dictionary!, "TabsTrigger").map((element) => jsxProps(element).value)).toEqual(["offline", "confirmed"]);
});

test("empty state explains offline limits and recovers from loading failure", async ({ page }) => {
  const mock = await mockKnowledge(page, { statsFail: true });
  await open(page);
  await expect(page.getByTestId("business-knowledge-panel").getByRole("alert")).toContainText("知识库暂时无法访问");
  mock.recover();
  await page.getByRole("button", { name: "刷新知识库" }).click();
  await expect(page.getByText("尚未导入资料", { exact: true })).toBeVisible();
  await expect(page.getByText(/不是训练模型/)).toBeVisible();
  await expect(page.getByText(/32 MiB/)).toBeVisible();
});

test("uploads sequential batches, reports conversion, and skips successful files on reselection", async ({ page }) => {
  const mock = await mockKnowledge(page);
  await open(page);
  await page.getByLabel("导入知识域", { exact: true }).fill("海关");
  const files = Array.from({ length: 21 }, (_, index) => ({ name: index === 20 ? "legacy.et" : `dict-${index}.csv`, mimeType: "text/csv", buffer: CSV }));
  await page.getByTestId("knowledge-file-input").setInputFiles(files);
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("21 / 21");
  await expect.poll(() => mock.state().calls.length).toBe(2);
  expect(mock.state().calls.map((call) => call.paths.length)).toEqual([20, 1]);
  expect(mock.state().calls.every((call) => call.authorization === "Bearer alice-token" && call.namespace === "海关"
    && call.body.includes('name="understanding"') && call.body.includes('name="model_provider"')
    && !call.body.includes('name="username"'))).toBe(true);
  await expect(page.getByTestId("knowledge-import-results")).toContainText("待格式处理");
  await expect(page.getByTestId("knowledge-import-results").locator("li")).toHaveCount(12);
  await page.getByTestId("knowledge-file-input").setInputFiles(files);
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("跳过 20");
});

test("large import guide explains hybrid CLI layout understanding", async ({ page }) => {
  await mockKnowledge(page);
  await open(page);
  await page.getByText("超过 2 万份资料？使用本机管理员命令更稳定", { exact: true }).click();
  const guide = page.getByTestId("knowledge-cli-guide");
  await expect(guide).toContainText("遇到未知表头、缺少表名等歧义时");
  await expect(guide).toContainText("--understanding auto");
  await expect(guide).toContainText("ET 的自动转换也完全在本机完成");
  await expect(guide).toContainText("PYTHONPATH=demo/chat .venv/bin/python -m business_knowledge");
  await expect(guide).toContainText("重复运行会跳过未变化的成功文件");
  await expect(guide.locator("pre code")).not.toContainText("\n+");
});

test("search displays provenance, codes, and untrusted excerpts as text", async ({ page }) => {
  await mockKnowledge(page, { documents: [knowledgeDocument("资料/海关.xlsx")] });
  await open(page);
  await page.getByLabel("检索词", { exact: true }).fill("TRADE_ID");
  await page.getByRole("button", { name: "检索知识", exact: true }).click();
  const results = page.getByTestId("knowledge-search-results");
  await expect(results.getByTestId("knowledge-search-groups")).toContainText("英文字段名");
  await expect(results.getByTestId("knowledge-search-result-table")).toContainText("TRADE_ID");
  await expect(results.getByTestId("knowledge-search-result-table").locator("tbody tr")).toHaveCount(1);
  for (const text of ["资料/海关.xlsx", "字段说明", "第 7 行", "海关", "VARCHAR(18)", "001=一般贸易", "推断，待核验", "旧版本（新导入失败）", "<img src=x onerror=alert(1)>"]) {
    await expect(results).toContainText(text);
  }
  await expect(results.locator("img")).toHaveCount(0);
  await page.screenshot({ path: test.info().outputPath("knowledge-desktop.png"), fullPage: true });
});

test("search category cards show ten table rows by default and paginate", async ({ page }) => {
  await mockKnowledge(page, { documents: [knowledgeDocument("资料/海关.xlsx")] });
  const results = Array.from({ length: 12 }, (_, index) => ({ ...hit, id: index + 1, field_name: `TRADE_ID_${index}` }));
  await page.route("**/v1/business-knowledge/search?**", (route) => route.fulfill({ json: { success: true, results } }));
  await open(page);
  await page.getByLabel("检索词", { exact: true }).fill("TRADE");
  await page.getByRole("button", { name: "检索知识", exact: true }).click();
  const search = page.getByTestId("knowledge-search-results");
  await expect(search.getByRole("tab", { name: /英文字段名/ })).toBeVisible();
  const table = search.getByTestId("knowledge-search-result-table");
  await expect(table.locator("tbody tr")).toHaveCount(10);
  await search.getByRole("button", { name: "下一页", exact: true }).click();
  await expect(table.locator("tbody tr")).toHaveCount(2);
});

test("table-name search shows one concise table summary instead of its fields", async ({ page }) => {
  await mockKnowledge(page, { documents: [knowledgeDocument("资料/海关.xlsx")] });
  await page.route("**/v1/business-knowledge/search?**", (route) => route.fulfill({ json: { success: true,
    results: [{ ...hit, table_field_total: 12, text: "行数: 500" }] } }));
  await open(page);
  await page.getByLabel("检索目标", { exact: true }).selectOption("table");
  await page.getByLabel("检索词", { exact: true }).fill("TRADE");
  await page.getByRole("button", { name: "检索知识", exact: true }).click();
  const results = page.getByTestId("knowledge-search-results");
  const table = results.getByTestId("knowledge-search-table-summary");
  await expect(table).toContainText("TRADE");
  await expect(table).toContainText("字段数量");
  await expect(table).toContainText("数据行数");
  await expect(table).toContainText("12");
  await expect(table).toContainText("500");
  await expect(table).not.toContainText("英文字段名");
});

test("table structure preview pages candidates and shows every field after selection", async ({ page }) => {
  await mockKnowledge(page, { documents: [knowledgeDocument("资料/海关.xlsx")] });
  await open(page);
  await page.getByLabel("数据表名筛选", { exact: true }).fill("报关单");
  await page.getByRole("button", { name: "预览知识库记录", exact: true }).click();
  const preview = page.getByTestId("knowledge-table-record-preview");
  await expect(preview).toContainText("匹配 1 张表；每页显示 10 张。");
  await expect(preview).toContainText("报关单表");
  await page.getByRole("button", { name: "查看 报关单表 的表结构", exact: true }).click();
  await expect(preview).toContainText("TRADE_ID");
  await expect(preview).toContainText("字段定义 / 类型");
  await expect(preview).toContainText("资料/海关.xlsx");
});

test("database settings preview resolves a Chinese table name and displays read-only sample rows", async ({ page }) => {
  await mockKnowledge(page);
  await page.goto("/e2e/database-table-preview");
  await page.getByLabel("数据表名称", { exact: true }).fill("报关单");
  await page.getByRole("button", { name: "查找连接数据库数据表", exact: true }).click();
  const options = page.getByTestId("database-table-options");
  await expect(options).toContainText("CUSTOMS_DECL");
  await expect(options).toContainText("离线业务知识");
  await options.getByRole("button", { name: /CUSTOMS_DECL/ }).click();
  const preview = page.getByTestId("database-table-preview");
  await expect(preview).toContainText("海关业务库");
  await expect(preview).toContainText("0110");
  await expect(preview.locator("tbody tr")).toHaveCount(2);
  await expect(preview).toContainText("不写入、不发送给模型");
});

test("database exploration generates a reviewable report and appends only confirmed corrections", async ({ page }) => {
  await mockKnowledge(page);
  await page.goto("/e2e/database-reconciliation");
  await page.getByRole("button", { name: "生成订正报告", exact: true }).click();
  const report = page.getByTestId("database-reconciliation-findings");
  await expect(page.getByTestId("database-reconciliation-summary")).toContainText("订正建议");
  await expect(report).toContainText("CUSTOMS_DECL.DECL_ID");
  await expect(report).toContainText("不会自动修改知识库");
  await page.getByRole("button", { name: "采纳已选订正", exact: true }).click();
  await expect(page.getByRole("button", { name: "订正已采纳", exact: true })).toBeDisabled();
});

test("full database structure sync records every readable table with a one-row existence probe", async ({ page }) => {
  await mockKnowledge(page);
  await page.goto("/e2e/database-reconciliation");
  await page.getByLabel("任务", { exact: true }).selectOption("full");
  await expect(page.getByRole("button", { name: "全量探查并同步离线知识", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "全量探查并同步离线知识", exact: true }).click();
  const summary = page.getByTestId("database-full-sync-summary");
  await expect(summary).toContainText("12000 / 12000");
  await expect(summary).toContainText("860000");
  await expect(summary).toContainText("全量结构同步完成");
  await expect(summary).toContainText("仅记录是否存在样本，不保存样本值");
});

test("toggle, backup, restoration and confirmed deletion use the authenticated account", async ({ page }) => {
  const mock = await mockKnowledge(page, { documents: [knowledgeDocument("资料/海关.xlsx")] });
  await open(page);
  await page.getByRole("switch", { name: "在分析中使用" }).click();
  await expect.poll(() => mock.state().enabled).toBe(false);
  await expect(page.getByRole("switch", { name: "在分析中使用" })).not.toBeChecked();
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "备份离线业务数据知识" }).click();
  expect((await downloading).suggestedFilename()).toBe("business-knowledge.sqlite3");
  await page.getByTestId("knowledge-restore-input").setInputFiles({ name: "business-knowledge.sqlite3", mimeType: "application/vnd.sqlite3", buffer: Buffer.from("SQLite format 3\0") });
  await expect(page.getByText("还原完成：覆盖 1 份，追加 2 份。", { exact: true })).toBeVisible();
  expect(mock.state().restoreTokens).toEqual(["Bearer alice-token"]);
  await page.getByRole("button", { name: "删除资料 资料/海关.xlsx" }).click();
  expect(mock.state().documents).toHaveLength(1);
  await expect(page.getByRole("alertdialog")).toContainText("离线业务知识库 SQLite");
  await expect(page.getByRole("alertdialog")).toContainText("不会删除电脑上的原始文件");
  await page.getByRole("alertdialog").getByRole("button", { name: "确认删除" }).click();
  await expect(page.getByText("尚未导入资料", { exact: true })).toBeVisible();
});

test("cancelling waits for current batch and leaves remaining files unsent", async ({ page }) => {
  let release = () => {}, started = false;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const mock = await mockKnowledge(page, { gate: async () => { started = true; await gate; } });
  await open(page);
  const files = Array.from({ length: 41 }, (_, index) => ({ name: `file-${index}.csv`, mimeType: "text/csv", buffer: CSV }));
  await page.getByTestId("knowledge-file-input").setInputFiles(files);
  await expect.poll(() => started).toBe(true);
  await page.getByRole("button", { name: "停止后续批次" }).click();
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("等待当前批次完成");
  release();
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("20 / 41");
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("未发送 21");
  expect(mock.state().calls).toHaveLength(1);
});

test("oversize file is visible as failed while valid files still import", async ({ page }) => {
  const mock = await mockKnowledge(page);
  await open(page);
  await page.getByTestId("knowledge-file-input").setInputFiles([
    { name: "too-large.csv", mimeType: "text/csv", buffer: Buffer.alloc(32 * 1024 * 1024 + 1) },
    { name: "valid.csv", mimeType: "text/csv", buffer: CSV },
  ]);
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("2 / 2");
  await expect(page.getByTestId("knowledge-import-results")).toContainText("32 MiB");
  expect(mock.state().calls[0].paths).toEqual(["valid.csv"]);
});

test("document pagination stays bounded and fits a narrow viewport", async ({ page }) => {
  const mock = await mockKnowledge(page, { documents: Array.from({ length: 45 }, (_, index) => knowledgeDocument(`folder/table-${index}.csv`, index + 1)) });
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  await expect(page.getByTestId("knowledge-documents").locator("li")).toHaveCount(20);
  await page.getByRole("button", { name: "下一页资料" }).click();
  await expect.poll(() => mock.state().offsets.includes(20)).toBe(true);
  await expect(page.getByTestId("knowledge-documents")).toContainText("folder/table-20.csv");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: test.info().outputPath("knowledge-narrow.png") });
});

test("account switch aborts stale requests and clears prior private knowledge", async ({ page }) => {
  let release = () => {}, started = false;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await mockKnowledge(page, { documents: [knowledgeDocument("alice-private.csv")], statsGate: async (token) => { if (token === "Bearer alice-token") { started = true; await gate; } } });
  await open(page);
  await expect.poll(() => started).toBe(true);
  await page.evaluate(() => localStorage.setItem("deepanalyze.authToken", "bob-token"));
  await page.getByRole("button", { name: "切换到 bob" }).click();
  release();
  await expect(page.getByText("尚未导入资料", { exact: true })).toBeVisible();
  await expect(page.getByText("alice-private.csv", { exact: true })).toHaveCount(0);
});

test("batch packing respects both file count and 48 MiB without changing input", () => {
  const files = Object.freeze(Array.from({ length: 3 }, (_, index) => Object.freeze({ name: `${index}.csv`, size: 17 * 1024 * 1024 })));
  const batches = [...knowledgeBatches(files)];
  expect(batches.map((batch) => batch.length)).toEqual([2, 1]);
  expect(batches.every((batch) => batch.reduce((total, file) => total + file.size, 0) <= MAX_BATCH_BYTES)).toBe(true);
  expect(files.map((file) => file.name)).toEqual(["0.csv", "1.csv", "2.csv"]);
  expect([...knowledgeBatches(Array.from({ length: 41 }, () => ({ size: 1 })))].map((batch) => batch.length)).toEqual([20, 20, 1]);
});

test("folder selection preserves the complete relative source path", async ({ page }) => {
  const mock = await mockKnowledge(page);
  const folder = test.info().outputPath("business-input"), nested = path.join(folder, "nested");
  await mkdir(nested, { recursive: true });
  await writeFile(path.join(nested, "schema.csv"), CSV);
  await open(page);
  await page.getByTestId("knowledge-folder-input").setInputFiles(folder);
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("1 / 1");
  expect(mock.state().calls[0].paths).toEqual(["business-input/nested/schema.csv"]);
});

test("server rate limiting pauses then resumes the same batch", async ({ page }) => {
  const mock = await mockKnowledge(page);
  let attempts = 0;
  await page.route("**/v1/business-knowledge/import", async (route) => {
    attempts += 1;
    if (attempts === 1) await route.fulfill({ status: 429, headers: { "Retry-After": "1" }, json: { detail: "请等待后重试" } });
    else await route.fallback();
  });
  await open(page);
  await page.getByTestId("knowledge-file-input").setInputFiles({ name: "schema.csv", mimeType: "text/csv", buffer: CSV });
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("请求受限");
  await expect(page.getByTestId("knowledge-import-progress")).toContainText("1 / 1");
  expect(mock.state().calls).toHaveLength(1);
  expect(attempts).toBe(2);
});

test("business rules show source snippet numbers and accept SQLite false flags", async ({ page }) => {
  await mockKnowledge(page, { documents: [knowledgeDocument("rules.docx")] });
  await page.route("**/v1/business-knowledge/search?**", (route) => route.fulfill({ json: { success: true,
    results: [{ ...hit, kind: "rule", source_path: "rules.docx", sheet_name: "", retained_previous_version: 0 }] } }));
  await open(page);
  await page.getByLabel("检索词", { exact: true }).fill("贸易规范");
  await page.getByRole("button", { name: "检索知识", exact: true }).click();
  const results = page.getByTestId("knowledge-search-results");
  await expect(results).toContainText("第 7 片段");
  await expect(results).not.toContainText("第 7 行");
  await expect(results).not.toContainText("旧版本（新导入失败）");
});

test("failed deletion keeps its confirmation open and explains recovery inside the dialog", async ({ page }) => {
  const mock = await mockKnowledge(page, { documents: [knowledgeDocument("schema.csv")] });
  await page.route("**/v1/business-knowledge/documents/1", (route) => route.fulfill({ status: 503, json: { detail: "删除暂时失败，请重试。" } }));
  await open(page);
  await page.getByRole("button", { name: "删除资料 schema.csv" }).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByRole("button", { name: "确认删除" }).click();
  await expect(dialog.getByRole("alert")).toContainText("删除暂时失败，请重试");
  expect(mock.state().documents).toHaveLength(1);
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(dialog).not.toBeVisible();
});

test("stopping future batches does not hide a failure in the current upload", async ({ page }) => {
  await mockKnowledge(page);
  let release = () => {}, started = false;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/v1/business-knowledge/import", async (route) => {
    started = true; await gate;
    await route.fulfill({ status: 503, json: { detail: "本批上传失败。" } });
  });
  await open(page);
  await page.getByTestId("knowledge-file-input").setInputFiles(Array.from({ length: 21 }, (_, index) => ({ name: `${index}.csv`, mimeType: "text/csv", buffer: CSV })));
  await expect.poll(() => started).toBe(true);
  await page.getByRole("button", { name: "停止后续批次" }).click();
  release();
  const progress = page.getByTestId("knowledge-import-progress");
  await expect(progress).toContainText("本次导入中断");
  await expect(progress).toContainText("失败 20");
  await expect(progress).toContainText("未发送 1");
});
