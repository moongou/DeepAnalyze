// 表描述页的纯函数单测：node --test tests/
// descriptions.ts 没有引入其他模块，用项目自带的 TypeScript 编译器转成 JavaScript 后在 Node 里执行。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/descriptions.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const lib = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

const FORMATS = [".docx", ".xlsx", ".txt", ".md"];

test("PDF、旧版 Word 和不支持的格式在选择时就说明原因", () => {
  assert.match(lib.fileRejection("扫描件.PDF", FORMATS), /不做 PDF 识别/);
  assert.match(lib.fileRejection("说明.doc", FORMATS), /另存为 .docx/);
  assert.equal(lib.fileRejection("说明.exe", FORMATS), "不支持此格式。");
  assert.equal(lib.fileRejection("说明.DOCX", FORMATS), "");
  // 后端还没返回格式清单时不拦任何文件，交给后端判断
  assert.equal(lib.fileRejection("说明.exe", []), "");
});

test("只有排队中和整理中的任务算进行中", () => {
  assert.equal(lib.jobActive(null), false);
  assert.equal(lib.jobActive({ status: "queued" }), true);
  assert.equal(lib.jobActive({ status: "running" }), true);
  for (const status of ["done", "failed", "cancelled"]) assert.equal(lib.jobActive({ status }), false);
});

test("出处标记写成看得懂的文字", () => {
  assert.equal(lib.anchorLabel("paragraph:4"), "段 4");
  assert.equal(lib.anchorLabel("line:12"), "行 12");
  assert.equal(lib.anchorLabel("sheet:字段说明:row:9"), "Sheet「字段说明」第 9 行");
  assert.equal(lib.anchorLabel("paragraph:3#L2"), "段 3（第 2 行/段）");
  assert.equal(lib.anchorLabel(""), "");
});

test("没有采用的部分拼成一句话，全部采用时为空", () => {
  assert.equal(lib.droppedText({ bad_name: 0, no_evidence: 0, bad_field: 0, bad_quote: 0 }), "");
  assert.equal(lib.droppedText(undefined), "");
  assert.equal(lib.droppedText({ bad_name: 2, no_evidence: 1, bad_field: 0, bad_quote: 3 }),
    "表名在资料里找不到 2 张；没有逐字引文 1 张；引文与原文不一致 3 条");
});

test("上传结果说明成功几份、几份沿用原件、哪几份失败", () => {
  assert.equal(lib.uploadSummary([{ filename: "a.docx", ok: true, id: "1" }]), "读取成功 1 份。");
  assert.equal(lib.uploadSummary([
    { filename: "a.docx", ok: true, id: "1" }, { filename: "b.xlsx", ok: true, id: "2", duplicate: true },
    { filename: "c.pdf", ok: false, error: "不做 PDF 识别。" },
  ]), "读取成功 2 份（其中 1 份之前已上传，沿用原件），没有读取成功 1 份。c.pdf：不做 PDF 识别。");
  assert.equal(lib.uploadSummary([{ filename: "a.pdf", ok: false }]), "读取成功 0 份，没有读取成功 1 份。a.pdf：读取失败。");
  assert.equal(lib.uploadSummary([]), "读取成功 0 份。");
});

test("别名按中英文逗号、顿号和换行拆开并去重", () => {
  assert.deepEqual(lib.splitAliases("报关单明细，进口报关单、报关单明细\nexport declarations"), ["报关单明细", "进口报关单", "export declarations"]);
  assert.deepEqual(lib.splitAliases("  "), []);
});

test("人工关联默认选已经对应上的数据源，其次是 MaxCompute", () => {
  const sources = [{ id: "pg", dbType: "postgresql" }, { id: "mc", dbType: "maxcompute" }];
  assert.equal(lib.preferredSource(sources, []), "mc");
  assert.equal(lib.preferredSource(sources, [{ source_id: "pg", physical: "t", label: "", manual: true }]), "pg");
  assert.equal(lib.preferredSource([{ id: "pg", dbType: "postgresql" }], []), "pg");
  assert.equal(lib.preferredSource([], []), "");
});
