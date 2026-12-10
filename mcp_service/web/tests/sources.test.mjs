// 数据源表单字段规则的单测：node --test tests/
// sources.ts 没有引入其他模块，用项目自带的 TypeScript 编译器转成 JavaScript 后在 Node 里执行。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/sources.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const sources = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

test("MaxCompute 表单用的是应用自己的字段名，不再出现早期版本的另一套写法", () => {
  const config = sources.newConfig("maxcompute");
  assert.deepEqual(Object.keys(config).sort(), [
    "database", "host", "logview_host", "password", "properties", "quota_name", "schema", "tunnel_endpoint", "user",
  ]);
  for (const legacy of ["endpoint", "project", "access_id", "access_key", "prefer_tunnel"]) {
    assert.equal(legacy in config, false, legacy);
  }
});

test("结果读取方式：服务端保存的布尔值对应三个选项，选“自动”时不带这个字段", () => {
  const base = sources.newConfig("maxcompute");
  assert.equal(sources.readModeOf(base), "auto");
  assert.equal(sources.readModeOf({ ...base, use_instance_tunnel: false }), "false");
  assert.equal(sources.readModeOf({ ...base, use_instance_tunnel: true }), "true");
  assert.equal(sources.readModeOf({ ...base, use_instance_tunnel: "  " }), "auto");
  assert.equal(sources.readModeOf({ ...base, use_instance_tunnel: "0" }), "false");
  assert.equal(sources.readModeOf({ ...base, use_instance_tunnel: "on" }), "true");
  const onlyResult = sources.withReadMode(base, "false");
  assert.equal(onlyResult.use_instance_tunnel, "false");
  assert.equal("use_instance_tunnel" in sources.withReadMode(onlyResult, "auto"), false);
  // 其余参数原样保留，被改的对象不被改动
  assert.deepEqual(sources.withReadMode({ ...onlyResult, quota_name: "q" }, "true"), { ...base, use_instance_tunnel: "true", quota_name: "q" });
  assert.equal("use_instance_tunnel" in base, false);
});

test("三个选项与网页版“数据库设置”里的文字一致", () => {
  assert.deepEqual(sources.READ_MODES.map((mode) => mode.value), ["auto", "false", "true"]);
  assert.deepEqual(sources.READ_MODES.map((mode) => mode.label), [
    "自动（优先 Tunnel，失败回退 Result 接口）",
    "仅 Result 接口（私网没有 Tunnel 路由时选用）",
    "优先 Tunnel（失败回退 Result 接口）",
  ]);
});

test("关系库表单：主机、端口、数据库、用户名、密码与连接属性", () => {
  const config = sources.newConfig("postgresql");
  assert.deepEqual(config, { host: "", port: "5432", database: "", user: "", password: "", properties: "" });
  assert.equal(sources.newConfig("unknown").port, "");
});

test("连接目标摘要只含非密钥字段", () => {
  const config = { ...sources.newConfig("maxcompute"), host: "http://service/api", database: "dw", user: "ak", password: "secret" };
  const summary = sources.targetSummary("maxcompute", config);
  assert.equal(summary, "project=dw · endpoint=http://service/api");
  assert.equal(summary.includes("secret"), false);
  assert.equal(summary.includes("ak"), false);
  assert.equal(sources.targetSummary("postgresql", { host: "10.0.0.5", port: "5432", database: "cus", password: "x" }), "10.0.0.5:5432/cus");
});
