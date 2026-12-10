// 业务知识导入提示的单测：node --test tests/
// knowledge-import.ts 没有引入其他模块，用项目自带的 TypeScript 编译器转成 JavaScript 后在 Node 里执行。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/knowledge-import.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { importNotice } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("首次导入、内容更新、内容未变各有一句提示，都不带告警", () => {
  assert.deepEqual(importNotice("dictionary.csv", { status: "imported", entry_count: 12 }), {
    text: "已导入 dictionary.csv：12 条。",
    warn: false,
  });
  assert.deepEqual(importNotice("dictionary.csv", { status: "updated", entry_count: 13 }), {
    text: "已更新 dictionary.csv：13 条，同名旧内容已替换。",
    warn: false,
  });
  assert.deepEqual(importNotice("dictionary.csv", { status: "unchanged", entry_count: 13 }), {
    text: "dictionary.csv 内容没有变化，未重复导入。",
    warn: false,
  });
});

test("解析提示附在提示后面并转为告警，最多列出三条、单条截断", () => {
  const warnings = ["a".repeat(100), "第二条", "第三条", "第四条", "第五条"];
  const notice = importNotice("dictionary.xlsx", { status: "imported", entry_count: 3, warnings });
  assert.equal(notice.warn, true);
  assert.equal(notice.text, `已导入 dictionary.xlsx：3 条。解析提示：${"a".repeat(80)}…；第二条；第三条 等 5 条。`);
});

test("导入成功但没有解析出任何条目时按告警提示", () => {
  const notice = importNotice("empty.csv", { status: "imported", entry_count: 0, warnings: [] });
  assert.equal(notice.warn, true);
  assert.equal(notice.text, "已导入 empty.csv，但没有解析出任何条目，请检查文件内容。");
});

test("缺失或异常的字段不会让页面报错", () => {
  assert.deepEqual(importNotice("dictionary.csv", {}), {
    text: "dictionary.csv 内容没有变化，未重复导入。",
    warn: false,
  });
  const notice = importNotice("dictionary.csv", { status: "imported", entry_count: "7", warnings: [null, "", "公式未求值"] });
  assert.equal(notice.text, "已导入 dictionary.csv：7 条。解析提示：公式未求值。");
  assert.equal(notice.warn, true);
});
