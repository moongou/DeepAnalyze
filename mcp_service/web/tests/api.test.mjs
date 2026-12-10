// 管理页地址计算的单测：node --test tests/
// api.ts 没有引入其他模块，用项目自带的 TypeScript 编译器转成 JavaScript 后在 Node 里执行。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/api.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const api = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

function withBaseURI(baseURI, run) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
  Object.defineProperty(globalThis, "document", { value: { baseURI }, configurable: true });
  try {
    return run();
  } finally {
    if (previous) Object.defineProperty(globalThis, "document", previous);
    else delete globalThis.document;
  }
}

test("hash 路由的 fragment 与查询串不属于部署根目录", () => {
  assert.equal(api.baseUrlFrom("http://127.0.0.1:18300/#/models"), "http://127.0.0.1:18300/");
  assert.equal(api.baseUrlFrom("http://10.0.0.8:8300/#/runs?x=1"), "http://10.0.0.8:8300/");
  assert.equal(api.baseUrlFrom("https://gw.example.com/deepanalyze/#/console"), "https://gw.example.com/deepanalyze/");
});

test("根目录、路径前缀与 html 入口都以 / 结尾", () => {
  assert.equal(api.baseUrlFrom("http://host:8300"), "http://host:8300/");
  assert.equal(api.baseUrlFrom("http://host:8300/index.html"), "http://host:8300/");
  assert.equal(api.baseUrlFrom("http://host:8300/console/index.html#/tokens"), "http://host:8300/console/");
  assert.equal(api.baseUrlFrom("http://host:8300/admin/page.htm"), "http://host:8300/admin/");
  assert.equal(api.baseUrlFrom("not a url"), "/");
});

test("子页面里的接口地址落在路径上，而不是 fragment 里", () => {
  withBaseURI("http://127.0.0.1:18300/#/models", () => {
    assert.equal(`${api.baseUrl()}admin/api/models/test`, "http://127.0.0.1:18300/admin/api/models/test");
    assert.equal(api.resolvePath("/workspace-files/mcp/s1/generated/a%20b.png"), "http://127.0.0.1:18300/workspace-files/mcp/s1/generated/a%20b.png");
  });
});

test("报告里已编码的地址不会被再次编码", () => {
  withBaseURI("http://host:8300/#/runs", () => {
    assert.equal(api.resolvePath("/workspace-files/mcp/%E6%8A%A5%E5%91%8A.md"), "http://host:8300/workspace-files/mcp/%E6%8A%A5%E5%91%8A.md");
  });
});

test("产物下载地址：工作区相对路径按段编码", () => {
  withBaseURI("http://host:8300/", () => {
    assert.equal(
      api.fileUrl("mcp/s1/generated/年度 报告#1.pdf", true),
      "http://host:8300/workspace-files/mcp/s1/generated/%E5%B9%B4%E5%BA%A6%20%E6%8A%A5%E5%91%8A%231.pdf?download=1",
    );
    assert.equal(api.fileUrl("/mcp/s1/generated/chart.png"), "http://host:8300/workspace-files/mcp/s1/generated/chart.png");
  });
});
