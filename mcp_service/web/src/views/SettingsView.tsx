import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { RefreshCw, RotateCw, Save } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import type { SettingsState, SettingsValues } from "../lib/types";
import { Badge, Button, Card, Field, Input, Notice, PageHeader, Select } from "../components/ui";

const LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"];

export function SettingsView() {
  const [state, setState] = useState<SettingsState | null>(null);
  const [form, setForm] = useState<SettingsValues | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [logPath, setLogPath] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ tone: "ok" | "warn" | "error"; text: string } | null>(null);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [s, l] = await Promise.all([
        api.get<SettingsState>("/settings"),
        api.get<{ lines: string[]; path: string }>("/service/logs?lines=200"),
      ]);
      setState(s);
      setForm({ ...s.values });
      setLogs(l.lines ?? []);
      setLogPath(l.path ?? "");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  function locked(key: string): boolean {
    return Boolean(state?.env_locked?.includes(key));
  }

  function lockHint(key: string): string | undefined {
    if (!locked(key)) return undefined;
    const envName = state?.env_names?.[key];
    if (state?.container && (key === "host" || key === "port" || key === "admin_port")) {
      return `容器模式下由环境变量 ${envName || key} 决定（docker run -e 指定），修改后需重新创建容器。`;
    }
    return `已由环境变量 ${envName || key} 锁定，页面修改不会覆盖。`;
  }

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const payload: Record<string, unknown> = {
        host: form.host.trim(),
        port: form.port,
        admin_port: form.admin_port || null,
        public_base_url: form.public_base_url.trim(),
        owner: form.owner.trim(),
        max_concurrent_runs: Number(form.max_concurrent_runs),
        run_timeout_minutes: Number(form.run_timeout_minutes),
        log_level: form.log_level,
      };
      for (const key of state?.env_locked ?? []) {
        delete payload[key];
      }
      const resp = await api.put<{ changed: string[]; state: SettingsState }>("/settings", payload);
      setState(resp.state);
      setForm({ ...resp.state.values });
      if (resp.state.restart_pending.length > 0) {
        setNotice({
          tone: "warn",
          text: `配置已写入 settings.json；以下项目需重启服务生效：${resp.state.restart_pending.join("、")}。`,
        });
      } else {
        setNotice({ tone: "ok", text: "设置已保存并立即生效。" });
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleRestart() {
    if (!window.confirm("确定重启 MCP 服务吗？正在进行的分析任务将被中断；无进程守护时需手动重新拉起。")) return;
    setBusy(true);
    setError("");
    try {
      const resp = await api.post<{ message?: string }>("/service/restart");
      setNotice({ tone: "warn", text: resp.message || "已发送重启信号，请稍后刷新页面。" });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function refreshLogs() {
    try {
      const l = await api.get<{ lines: string[]; path: string }>("/service/logs?lines=200");
      setLogs(l.lines ?? []);
      setLogPath(l.path ?? "");
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="服务设置与运行日志"
        description="调整监听地址、端口、外部访问地址、并发上限与超时时间。端口和监听地址改动后需重启服务生效。"
        actions={
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </Button>
            <Button size="sm" variant="danger" onClick={() => void handleRestart()} disabled={busy}>
              <RotateCw className="h-3.5 w-3.5" />
              重启服务
            </Button>
          </div>
        }
      />

      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone={notice.tone}>{notice.text}</Notice> : null}
      {state?.container ? (
        <Notice tone="neutral">
          容器模式：这里显示的是容器内端口，对外的地址与端口由 <span className="font-mono">docker run -p 宿主端口:容器端口</span>{" "}
          决定，无需进入容器修改。要更换容器内端口，用 <span className="font-mono">-e DEEPANALYZE_MCP_PORT=端口</span> 重新创建容器。
        </Notice>
      ) : null}

      {state?.restart_pending?.length ? (
        <Notice tone="warn">
          待重启生效项：{state.restart_pending.join("、")}。
        </Notice>
      ) : null}

      {form && state ? (
        <>
          <Card title="运行参数">
            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="监听地址（需重启）" hint={lockHint("host") ?? "默认 0.0.0.0；仅本机访问可填 127.0.0.1"}>
                  <Input
                    value={form.host}
                    disabled={locked("host")}
                    onChange={(e) => setForm({ ...form, host: e.target.value })}
                  />
                </Field>
                <Field label="主服务端口（需重启）" hint={lockHint("port") ?? "默认 8300；提供 /mcp（未开独立管理端口时也提供管理页）"}>
                  <Input
                    type="number"
                    min={1}
                    max={65535}
                    value={form.port ?? ""}
                    disabled={locked("port")}
                    onChange={(e) => setForm({ ...form, port: e.target.value ? Number(e.target.value) : null })}
                  />
                </Field>
                <Field
                  label="独立管理端口（可选，需重启）"
                  hint={lockHint("admin_port") ?? "留空表示共用主端口；填写后主端口只暴露 /mcp 与 /healthz，便于按网段隔离"}
                >
                  <Input
                    type="number"
                    min={1}
                    max={65535}
                    value={form.admin_port ?? ""}
                    disabled={locked("admin_port")}
                    onChange={(e) =>
                      setForm({ ...form, admin_port: e.target.value ? Number(e.target.value) : null })
                    }
                    placeholder="留空则单端口运行"
                  />
                </Field>
                <Field
                  label="外部访问地址（即时生效）"
                  hint={lockHint("public_base_url") ?? "反代或端口映射时填写，例如 https://mcp.intra.local:8443/da"}
                >
                  <Input
                    value={form.public_base_url}
                    disabled={locked("public_base_url")}
                    onChange={(e) => setForm({ ...form, public_base_url: e.target.value })}
                    placeholder="留空时根据请求头自动推导"
                  />
                </Field>
                <Field label="最大并发分析数（即时生效）" hint={lockHint("max_concurrent_runs") ?? "建议 1–4，视主机 CPU/内存调整"}>
                  <Input
                    type="number"
                    min={1}
                    max={16}
                    value={form.max_concurrent_runs}
                    disabled={locked("max_concurrent_runs")}
                    onChange={(e) => setForm({ ...form, max_concurrent_runs: Number(e.target.value) })}
                  />
                </Field>
                <Field label="单次分析超时（分钟，即时生效）" hint={lockHint("run_timeout_minutes") ?? "范围 5–1440 分钟"}>
                  <Input
                    type="number"
                    min={5}
                    max={1440}
                    value={form.run_timeout_minutes}
                    disabled={locked("run_timeout_minutes")}
                    onChange={(e) => setForm({ ...form, run_timeout_minutes: Number(e.target.value) })}
                  />
                </Field>
                <Field label="配置归属账户（需重启）" hint={lockHint("owner") ?? "对应数据目录 configs/<账户>/，通常保持 mcp"}>
                  <Input
                    value={form.owner}
                    disabled={locked("owner")}
                    onChange={(e) => setForm({ ...form, owner: e.target.value })}
                  />
                </Field>
                <Field label="日志级别（需重启）" hint={lockHint("log_level")}>
                  <Select
                    value={form.log_level}
                    disabled={locked("log_level")}
                    onChange={(e) => setForm({ ...form, log_level: e.target.value })}
                  >
                    {LOG_LEVELS.map((lvl) => (
                      <option key={lvl} value={lvl}>
                        {lvl}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              <Button type="submit" variant="primary" disabled={busy}>
                <Save className="h-3.5 w-3.5" />
                保存设置
              </Button>
            </form>
          </Card>

          <Card title="持久化目录路径">
            <dl className="grid gap-2 text-xs sm:grid-cols-2">
              {Object.entries(state.paths).map(([k, v]) => (
                <div key={k} className="rounded border bg-background px-3 py-2">
                  <dt className="text-muted-foreground">{k}</dt>
                  <dd className="mt-0.5 break-all font-mono">{v}</dd>
                </div>
              ))}
            </dl>
          </Card>
        </>
      ) : null}

      <Card
        title="服务日志（最近 200 行）"
        description={logPath || "尚未生成日志文件"}
        actions={
          <div className="flex items-center gap-2">
            <Badge>{logs.length} 行</Badge>
            <Button size="sm" onClick={() => void refreshLogs()}>
              <RefreshCw className="h-3.5 w-3.5" />
              刷新日志
            </Button>
          </div>
        }
      >
        <pre className="max-h-96 overflow-auto scroll-thin whitespace-pre-wrap break-all rounded-md border bg-background p-3 font-mono text-[11px] leading-5">
          {logs.length ? logs.join("\n") : "暂无日志输出。"}
        </pre>
      </Card>
    </div>
  );
}
