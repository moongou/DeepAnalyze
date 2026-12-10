import { useCallback, useEffect, useRef, useState } from "react";
import { Download, Play, Plug, PlugZap, Send, Square, Wrench } from "lucide-react";
import { api, errorMessage, fileUrl } from "../lib/api";
import { formatBytes, formatDuration, statusLabel, statusTone } from "../lib/format";
import { defaultMcpUrl, loadSavedConsoleToken, McpSession, saveConsoleToken } from "../lib/mcp";
import type { McpCallOutcome } from "../lib/mcp";
import type { McpToolInfo, RunEvent, RunResult, RunStatus, SourceConnection } from "../lib/types";
import { Badge, Button, Card, EmptyState, Field, Input, Notice, PageHeader, Select, Textarea } from "../components/ui";
import { Markdown } from "../components/Markdown";

// 取值必须与 start_analysis 工具的定义一致（mcp_service.analysis_tools）。
const REPORT_FORMATS = ["md", "pdf", "docx", "pptx", "xlsx"] as const;
const FORMAT_LABELS: Record<string, string> = { md: "Markdown", pdf: "PDF", docx: "Word", pptx: "PPT", xlsx: "Excel" };
const STRATEGIES = [
  { value: "聚焦诉求", label: "聚焦诉求（默认）" },
  { value: "适度扩展", label: "适度扩展" },
  { value: "广泛延展", label: "广泛延展" },
];
const LANGUAGES = [
  { value: "zh-CN", label: "中文报告" },
  { value: "en", label: "English report" },
];

interface SchemaProperty {
  type?: string | string[];
  description?: string;
  default?: unknown;
  enum?: unknown[];
  anyOf?: { type?: string }[];
}

function propKind(prop: SchemaProperty): "boolean" | "number" | "json" | "string" {
  const types: string[] = [];
  if (typeof prop.type === "string") types.push(prop.type);
  else if (Array.isArray(prop.type)) types.push(...prop.type);
  if (Array.isArray(prop.anyOf)) {
    for (const item of prop.anyOf) {
      if (item.type && item.type !== "null") types.push(item.type);
    }
  }
  if (types.includes("boolean")) return "boolean";
  if (types.includes("integer") || types.includes("number")) return "number";
  if (types.includes("array") || types.includes("object")) return "json";
  return "string";
}

function defaultArgsFor(tool: McpToolInfo): Record<string, string> {
  const props = (tool.inputSchema?.properties ?? {}) as Record<string, SchemaProperty>;
  const out: Record<string, string> = {};
  for (const [name, prop] of Object.entries(props)) {
    if (prop.default !== undefined && prop.default !== null) {
      out[name] = typeof prop.default === "object" ? JSON.stringify(prop.default) : String(prop.default);
    } else {
      out[name] = "";
    }
  }
  return out;
}

export function ConsoleView({
  presetToken,
  onConsumePresetToken,
  onOpenRun,
}: {
  presetToken?: string;
  onConsumePresetToken?: () => void;
  onOpenRun: (runId: string) => void;
}) {
  const [endpoint, setEndpoint] = useState(defaultMcpUrl());
  const [token, setToken] = useState(() => presetToken || loadSavedConsoleToken());
  const [connecting, setConnecting] = useState(false);
  const [connected, setConnected] = useState(false);
  const [serverInfo, setServerInfo] = useState<{ name: string; version: string } | null>(null);
  const [tools, setTools] = useState<McpToolInfo[]>([]);
  const [error, setError] = useState("");
  const sessionRef = useRef<McpSession | null>(null);

  const [mode, setMode] = useState<"analysis" | "tool">("analysis");

  // 通用工具调用状态
  const [selectedTool, setSelectedTool] = useState<string>("");
  const [argValues, setArgValues] = useState<Record<string, string>>({});
  const [rawJsonMode, setRawJsonMode] = useState(false);
  const [rawJsonText, setRawJsonText] = useState("{}");
  const [calling, setCalling] = useState(false);
  const [outcome, setOutcome] = useState<McpCallOutcome | null>(null);

  // 快捷分析（经由 MCP start_analysis）状态
  const [sources, setSources] = useState<SourceConnection[]>([]);
  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [question, setQuestion] = useState("");
  const [sessionId, setSessionId] = useState("");
  const [reportFormats, setReportFormats] = useState<string[]>(["md"]);
  const [strategy, setStrategy] = useState("聚焦诉求");
  const [language, setLanguage] = useState("zh-CN");
  const [activeRunId, setActiveRunId] = useState("");
  const [runStatus, setRunStatus] = useState<RunStatus | null>(null);
  const [runResult, setRunResult] = useState<RunResult | null>(null);
  const [streamText, setStreamText] = useState("");
  const [resultTab, setResultTab] = useState<"report" | "answer" | "stream">("report");
  const pollingAbortRef = useRef<boolean>(false);

  useEffect(() => {
    if (presetToken) {
      setToken(presetToken);
      saveConsoleToken(presetToken);
      onConsumePresetToken?.();
    }
  }, [presetToken, onConsumePresetToken]);

  useEffect(() => {
    void api
      .get<{ connections: SourceConnection[] }>("/sources")
      .then((resp) => setSources(resp.connections ?? []))
      .catch(() => {
        /* 诊断模式或无数据源时不阻断 */
      });
  }, []);

  useEffect(() => {
    return () => {
      pollingAbortRef.current = true;
      void sessionRef.current?.close();
    };
  }, []);

  const disconnect = useCallback(async () => {
    await sessionRef.current?.close();
    sessionRef.current = null;
    setConnected(false);
    setServerInfo(null);
    setTools([]);
  }, []);

  async function handleConnect() {
    setError("");
    setConnecting(true);
    try {
      await disconnect();
      const session = await McpSession.connect(endpoint, token);
      const list = await session.listTools();
      sessionRef.current = session;
      saveConsoleToken(token.trim());
      setConnected(true);
      setServerInfo(session.serverInfo);
      setTools(list);
      if (list.length > 0 && !selectedTool) {
        setSelectedTool(list[0].name);
        setArgValues(defaultArgsFor(list[0]));
      }
    } catch (err) {
      setError(`连接 MCP 失败：${errorMessage(err)}`);
      setConnected(false);
    } finally {
      setConnecting(false);
    }
  }

  function selectTool(tool: McpToolInfo) {
    setMode("tool");
    setSelectedTool(tool.name);
    const defaults = defaultArgsFor(tool);
    setArgValues(defaults);
    setRawJsonText("{}");
    setOutcome(null);
    setError("");
  }

  async function handleCallTool() {
    const session = sessionRef.current;
    const tool = tools.find((t) => t.name === selectedTool);
    if (!session || !tool) return;
    setError("");
    setCalling(true);
    setOutcome(null);
    try {
      let args: Record<string, unknown> = {};
      if (rawJsonMode) {
        const parsed = JSON.parse(rawJsonText || "{}");
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("参数 JSON 必须是对象。");
        }
        args = parsed as Record<string, unknown>;
      } else {
        const props = (tool.inputSchema?.properties ?? {}) as Record<string, SchemaProperty>;
        const required = new Set(Array.isArray(tool.inputSchema?.required) ? (tool.inputSchema.required as string[]) : []);
        for (const [name, prop] of Object.entries(props)) {
          const raw = (argValues[name] ?? "").trim();
          if (!raw) {
            if (required.has(name)) throw new Error(`必填参数 ${name} 不能为空。`);
            continue;
          }
          const kind = propKind(prop);
          if (kind === "boolean") {
            args[name] = raw === "true" || raw === "1";
          } else if (kind === "number") {
            const num = Number(raw);
            if (Number.isNaN(num)) throw new Error(`参数 ${name} 必须是数字。`);
            args[name] = num;
          } else if (kind === "json") {
            try {
              args[name] = JSON.parse(raw);
            } catch {
              throw new Error(`参数 ${name} 需要合法的 JSON 格式。`);
            }
          } else {
            args[name] = raw;
          }
        }
      }
      const res = await session.callTool(tool.name, args);
      setOutcome(res);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setCalling(false);
    }
  }

  const pollRun = useCallback(async (runId: string) => {
    pollingAbortRef.current = false;
    let seq = 0;
    let accText = "";
    while (!pollingAbortRef.current) {
      try {
        const [evResp, st] = await Promise.all([
          // seq 是继续读取的游标（服务端返回的最后一条事件序号或最新序号）。
          api.get<{ events: RunEvent[]; seq: number; latest: number; status: string }>(
            `/runs/${encodeURIComponent(runId)}/events?after=${seq}&wait=15&limit=1000`,
          ),
          api.get<RunStatus>(`/runs/${encodeURIComponent(runId)}`),
        ]);
        if (pollingAbortRef.current) return;
        for (const ev of evResp.events ?? []) {
          if (ev.type === "delta" && ev.text) accText += ev.text;
        }
        seq = evResp.seq ?? seq;
        setStreamText(accText);
        setRunStatus(st);
        if (st.status === "completed" || st.status === "failed" || st.status === "cancelled") {
          const res = await api.get<RunResult>(`/runs/${encodeURIComponent(runId)}/result`);
          if (!pollingAbortRef.current) {
            setRunResult(res);
            setResultTab(res.report_md ? "report" : res.answer_md ? "answer" : "stream");
          }
          return;
        }
      } catch (err) {
        if (!pollingAbortRef.current) setError(`读取分析进度失败：${errorMessage(err)}`);
        return;
      }
    }
  }, []);

  async function handleStartAnalysis() {
    const session = sessionRef.current;
    if (!session) {
      setError("请先填入访问令牌并点击“连接 MCP”。");
      return;
    }
    if (!question.trim()) {
      setError("请输入分析问题。");
      return;
    }
    setError("");
    setCalling(true);
    setRunStatus(null);
    setRunResult(null);
    setStreamText("");
    setResultTab("stream");
    pollingAbortRef.current = true;
    try {
      const args: Record<string, unknown> = {
        question: question.trim(),
        report_types: reportFormats.length ? reportFormats : ["md"],
        strategy,
        analysis_language: language,
      };
      if (sessionId.trim()) args.session_id = sessionId.trim();
      if (selectedSources.length > 0) args.data_source_ids = selectedSources;
      const res = await session.callTool("start_analysis", args);
      if (res.isError) {
        throw new Error(res.text || "start_analysis 返回错误");
      }
      const payload = (res.json ?? {}) as { run_id?: string; session_id?: string };
      if (!payload.run_id) {
        throw new Error("未收到 run_id：" + res.text);
      }
      setActiveRunId(payload.run_id);
      if (payload.session_id) setSessionId(payload.session_id);
      void pollRun(payload.run_id);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setCalling(false);
    }
  }

  async function handleCancelActive() {
    const session = sessionRef.current;
    if (!session || !activeRunId) return;
    try {
      await session.callTool("cancel_analysis", { run_id: activeRunId });
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  function toggleSource(id: string) {
    setSelectedSources((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]));
  }

  function toggleFormat(fmt: string) {
    setReportFormats((prev) =>
      prev.includes(fmt) ? (prev.length > 1 ? prev.filter((f) => f !== fmt) : prev) : [...prev, fmt],
    );
  }

  const currentTool = tools.find((t) => t.name === selectedTool);
  const toolProps = ((currentTool?.inputSchema?.properties ?? {}) as Record<string, SchemaProperty>);
  const toolRequired = new Set(
    Array.isArray(currentTool?.inputSchema?.required) ? (currentTool!.inputSchema.required as string[]) : [],
  );

  return (
    <div className="space-y-5">
      <PageHeader
        title="MCP 测试台与分析工作区"
        description="使用官方 MCP TypeScript 客户端经由真实的 Streamable HTTP 协议连接 /mcp。既可逐一调试每个 MCP 工具，也可直接发起完整数据分析并实时查看过程、报告与图表。"
      />

      <Card title="MCP 客户端连接">
        <div className="grid gap-3 sm:grid-cols-12 items-end">
          <div className="sm:col-span-5">
            <Field label="MCP 端点地址">
              <Input value={endpoint} onChange={(e) => setEndpoint(e.target.value)} placeholder="http://.../mcp" />
            </Field>
          </div>
          <div className="sm:col-span-5">
            <Field label="Bearer 访问令牌" hint="在“访问令牌”页创建；仅保存在当前浏览器会话">
              <Input
                type="password"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="dam_..."
              />
            </Field>
          </div>
          <div className="sm:col-span-2 flex gap-2">
            {connected ? (
              <Button variant="secondary" className="w-full" onClick={() => void disconnect()}>
                <Plug className="h-3.5 w-3.5" />
                断开
              </Button>
            ) : (
              <Button variant="primary" className="w-full" onClick={() => void handleConnect()} disabled={connecting}>
                <PlugZap className="h-3.5 w-3.5" />
                {connecting ? "连接中…" : "连接 MCP"}
              </Button>
            )}
          </div>
        </div>
        {connected ? (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Badge tone="ok">已连接</Badge>
            {serverInfo ? (
              <span className="font-mono">
                {serverInfo.name} {serverInfo.version}
              </span>
            ) : null}
            <span>· 发现 {tools.length} 个工具</span>
          </div>
        ) : null}
      </Card>

      {error ? <Notice tone="error">{error}</Notice> : null}

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="lg:col-span-4 space-y-3">
          <Card title="操作入口">
            <div className="space-y-1.5">
              <button
                type="button"
                onClick={() => setMode("analysis")}
                className={`w-full rounded-md border px-3 py-2 text-left text-xs font-medium cursor-pointer ${
                  mode === "analysis" ? "border-foreground bg-secondary" : "bg-background hover:bg-secondary/50"
                }`}
              >
                <div className="flex items-center gap-2">
                  <Send className="h-3.5 w-3.5" />
                  发起数据分析（经由 start_analysis）
                </div>
                <div className="mt-0.5 text-[11px] font-normal text-muted-foreground">
                  完整数据代理体验：实时进度、正式报告与产物下载
                </div>
              </button>
            </div>

            <div className="mt-4 mb-2 flex items-center justify-between text-xs font-medium text-muted-foreground">
              <span className="flex items-center gap-1.5">
                <Wrench className="h-3.5 w-3.5" />
                MCP 工具列表（{tools.length}）
              </span>
            </div>
            {!connected ? (
              <EmptyState text="连接 MCP 后自动列出全部工具。" />
            ) : (
              <div className="max-h-[480px] overflow-y-auto scroll-thin space-y-1">
                {tools.map((t) => (
                  <button
                    key={t.name}
                    type="button"
                    onClick={() => selectTool(t)}
                    className={`w-full rounded-md border px-2.5 py-2 text-left text-xs cursor-pointer ${
                      mode === "tool" && selectedTool === t.name
                        ? "border-foreground bg-secondary"
                        : "bg-background hover:bg-secondary/50"
                    }`}
                  >
                    <div className="font-mono font-medium">{t.name}</div>
                    {t.description ? (
                      <div className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">{t.description}</div>
                    ) : null}
                  </button>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="lg:col-span-8 space-y-4">
          {mode === "analysis" ? (
            <>
              <Card
                title="经由 MCP 发起完整数据分析"
                description="与原 Data Agent 使用同一套分析引擎；留空数据源则默认使用全部已保存数据源。"
              >
                <div className="space-y-3">
                  <Field label="分析问题" required>
                    <Textarea
                      rows={4}
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      placeholder="输入业务分析目标，例如：统计最近 12 个月各月指标趋势、识别异常波动并生成分析报告…"
                    />
                  </Field>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <Field label="续接会话 ID（可选）" hint="保留上次 session_id 可在原工作区上继续追问；清空则新建会话">
                      <div className="flex gap-1.5">
                        <Input
                          value={sessionId}
                          onChange={(e) => setSessionId(e.target.value)}
                          placeholder="留空自动创建新会话"
                        />
                        {sessionId ? (
                          <Button size="sm" onClick={() => setSessionId("")}>
                            新建
                          </Button>
                        ) : null}
                      </div>
                    </Field>
                    <Field label="期望报告格式">
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {REPORT_FORMATS.map((fmt) => (
                          <button
                            key={fmt}
                            type="button"
                            onClick={() => toggleFormat(fmt)}
                            title={fmt}
                            className={`rounded border px-2 py-1 text-xs cursor-pointer ${
                              reportFormats.includes(fmt)
                                ? "border-foreground bg-primary text-primary-foreground"
                                : "bg-background text-foreground hover:bg-secondary"
                            }`}
                          >
                            {FORMAT_LABELS[fmt] ?? fmt}
                          </button>
                        ))}
                      </div>
                    </Field>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <Field label="分析展开范围">
                      <Select value={strategy} onChange={(e) => setStrategy(e.target.value)}>
                        {STRATEGIES.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </Select>
                    </Field>
                    <Field label="报告语言">
                      <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                        {LANGUAGES.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  </div>

                  {sources.length > 0 ? (
                    <Field label="限定数据源（不选则默认全部已保存数据源）">
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {sources.map((src) => {
                          const active = selectedSources.includes(src.id);
                          return (
                            <button
                              key={src.id}
                              type="button"
                              onClick={() => toggleSource(src.id)}
                              className={`rounded border px-2.5 py-1 text-xs cursor-pointer ${
                                active
                                  ? "border-foreground bg-primary text-primary-foreground"
                                  : "bg-background text-foreground hover:bg-secondary"
                              }`}
                            >
                              {src.label || src.id} ({src.dbType})
                            </button>
                          );
                        })}
                      </div>
                    </Field>
                  ) : null}

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Button
                      variant="primary"
                      onClick={() => void handleStartAnalysis()}
                      disabled={calling || !connected}
                    >
                      <Play className="h-3.5 w-3.5" />
                      {calling ? "正在提交…" : "通过 MCP 发起分析"}
                    </Button>
                    {runStatus && (runStatus.status === "running" || runStatus.status === "queued") ? (
                      <Button variant="danger" onClick={() => void handleCancelActive()}>
                        <Square className="h-3.5 w-3.5" />
                        停止分析
                      </Button>
                    ) : null}
                    {activeRunId ? (
                      <Button variant="ghost" size="sm" onClick={() => onOpenRun(activeRunId)}>
                        在“运行记录”中打开
                      </Button>
                    ) : null}
                  </div>
                </div>
              </Card>

              {runStatus ? (
                <Card
                  title={`当前分析：${runStatus.run_id}`}
                  description={`阶段：${runStatus.phase} · 已用时 ${formatDuration(runStatus.elapsed_seconds)} · 事件 ${runStatus.events}`}
                  actions={
                    <div className="flex items-center gap-2">
                      <Badge tone={statusTone(runStatus.status)}>{statusLabel(runStatus.status)}</Badge>
                      {runStatus.tasks ? (
                        <Badge>
                          任务 {runStatus.tasks.completed}/{runStatus.tasks.total}
                          {runStatus.tasks.awaiting_review > 0 ? ` · 待验收 ${runStatus.tasks.awaiting_review}` : ""}
                          {runStatus.tasks.blocked > 0 ? ` · 受阻 ${runStatus.tasks.blocked}` : ""}
                        </Badge>
                      ) : null}
                    </div>
                  }
                >
                  {runStatus.error ? <Notice tone="error" className="mb-3">{runStatus.error.message}</Notice> : null}
                  {["queued", "running"].includes(runStatus.status) && runStatus.hint.includes("cancel_analysis") ? (
                    <Notice tone="warn" className="mb-3">{runStatus.hint}</Notice>
                  ) : null}
                  {/* 流程走完但一个任务都没登记：模型的任务计划没有通过应用校验，实际没有执行分析。 */}
                  {runStatus.status === "completed" && !runStatus.tasks?.total ? (
                    <Notice tone="warn" className="mb-3">{runStatus.hint}</Notice>
                  ) : null}

                  {runResult && runResult.artifacts.length > 0 ? (
                    <div className="mb-4 space-y-2">
                      <div className="text-xs font-medium">生成产物（{runResult.artifacts.length}）</div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {runResult.artifacts.map((art) => (
                          <div
                            key={art.path}
                            className="flex items-center justify-between gap-2 rounded-md border bg-background px-2.5 py-1.5 text-xs"
                          >
                            <div className="min-w-0">
                              <div className="truncate font-medium" title={art.name}>
                                {art.name}
                              </div>
                              <div className="text-[11px] text-muted-foreground">
                                {art.format} · {formatBytes(art.bytes)}
                              </div>
                            </div>
                            <a
                              href={fileUrl(art.path, true)}
                              className="inline-flex h-7 shrink-0 items-center gap-1 rounded border bg-secondary px-2 text-xs hover:opacity-90"
                            >
                              <Download className="h-3.5 w-3.5" />
                              下载
                            </a>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  <div className="mb-3 flex gap-1.5">
                    <Button size="sm" variant={resultTab === "report" ? "primary" : "secondary"} onClick={() => setResultTab("report")}>
                      正式报告
                    </Button>
                    <Button size="sm" variant={resultTab === "answer" ? "primary" : "secondary"} onClick={() => setResultTab("answer")}>
                      最终答复
                    </Button>
                    <Button size="sm" variant={resultTab === "stream" ? "primary" : "secondary"} onClick={() => setResultTab("stream")}>
                      实时输出流
                    </Button>
                  </div>

                  {resultTab === "report" ? (
                    runResult?.report_md ? (
                      <Markdown content={runResult.report_md} />
                    ) : (
                      <EmptyState text={runStatus.status === "completed" ? "本次运行未产生独立 Markdown 报告，可查看“最终答复”。" : "分析完成后将在此渲染完整报告…"} />
                    )
                  ) : resultTab === "answer" ? (
                    runResult?.answer_md ? (
                      <Markdown content={runResult.answer_md} />
                    ) : (
                      <EmptyState text="尚未产生最终答复。" />
                    )
                  ) : (
                    <pre className="max-h-[480px] overflow-auto scroll-thin whitespace-pre-wrap break-words rounded-md border bg-background p-3 font-mono text-xs leading-5">
                      {streamText || runStatus.output_tail || "等待输出…"}
                    </pre>
                  )}
                </Card>
              ) : null}
            </>
          ) : currentTool ? (
            <Card
              title={`调用工具：${currentTool.name}`}
              description={currentTool.description}
              actions={
                <Button size="sm" onClick={() => setRawJsonMode((v) => !v)}>
                  {rawJsonMode ? "切换表单模式" : "切换 JSON 模式"}
                </Button>
              }
            >
              <div className="space-y-3">
                {rawJsonMode ? (
                  <Field label="参数 JSON 对象">
                    <Textarea
                      rows={8}
                      className="font-mono text-xs"
                      value={rawJsonText}
                      onChange={(e) => setRawJsonText(e.target.value)}
                    />
                  </Field>
                ) : Object.keys(toolProps).length === 0 ? (
                  <div className="text-xs text-muted-foreground">该工具无需传入参数。</div>
                ) : (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {Object.entries(toolProps).map(([name, prop]) => {
                      const kind = propKind(prop);
                      const isReq = toolRequired.has(name);
                      return (
                        <div key={name} className={kind === "json" || name === "sql" || name === "question" ? "sm:col-span-2" : ""}>
                          <Field label={name} required={isReq} hint={prop.description}>
                            {kind === "json" || name === "sql" || name === "question" ? (
                              <Textarea
                                rows={3}
                                className="font-mono text-xs"
                                value={argValues[name] ?? ""}
                                onChange={(e) => setArgValues((prev) => ({ ...prev, [name]: e.target.value }))}
                                placeholder={kind === "json" ? "合法 JSON，如 [\"id1\"]" : ""}
                              />
                            ) : (
                              <Input
                                value={argValues[name] ?? ""}
                                onChange={(e) => setArgValues((prev) => ({ ...prev, [name]: e.target.value }))}
                                placeholder={kind === "boolean" ? "true / false" : ""}
                              />
                            )}
                          </Field>
                        </div>
                      );
                    })}
                  </div>
                )}

                <Button variant="primary" onClick={() => void handleCallTool()} disabled={calling || !connected}>
                  <Play className="h-3.5 w-3.5" />
                  {calling ? "调用中…" : "调用工具"}
                </Button>

                {outcome ? (
                  <div className="mt-4 space-y-2">
                    <div className="flex items-center gap-2 text-xs">
                      <Badge tone={outcome.isError ? "error" : "ok"}>
                        {outcome.isError ? "工具报错" : "调用成功"}
                      </Badge>
                      <span className="text-muted-foreground">耗时 {outcome.elapsedMs} ms</span>
                    </div>
                    <pre className="max-h-[480px] overflow-auto scroll-thin whitespace-pre-wrap break-words rounded-md border bg-background p-3 font-mono text-xs leading-5">
                      {outcome.json !== null ? JSON.stringify(outcome.json, null, 2) : outcome.text || "(无文本内容)"}
                    </pre>
                  </div>
                ) : null}
              </div>
            </Card>
          ) : (
            <Card>
              <EmptyState text="连接 MCP 后从左侧选择要测试的工具。" />
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
