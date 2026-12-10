import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import { formatBytes, formatDuration } from "../lib/format";
import type { Overview } from "../lib/types";
import { Badge, Button, Card, CopyButton, Notice, PageHeader } from "../components/ui";

export function OverviewView({ onNavigate }: { onNavigate: (tab: string) => void }) {
  const [data, setData] = useState<Overview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      setData(await api.get<Overview>("/overview"));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const mcpUrl = data?.connection.mcp_url || "";
  const clientConfigSnippet = mcpUrl
    ? JSON.stringify(
        {
          mcpServers: {
            "deepanalyze-mcp": {
              type: "streamable-http",
              url: mcpUrl,
              headers: {
                Authorization: "Bearer <在此替换为访问令牌>",
              },
            },
          },
        },
        null,
        2,
      )
    : "";

  return (
    <div className="space-y-5">
      <PageHeader
        title="服务概览"
        description="查看运行状态、外部 MCP 接入地址与数据目录使用情况。"
        actions={
          <Button size="sm" onClick={() => void load()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </Button>
        }
      />

      {error ? <Notice tone="error">{error}</Notice> : null}

      {data?.restart_pending?.length ? (
        <Notice tone="warn">
          以下服务设置已修改，需重启服务后生效：{data.restart_pending.join("、")}。可前往“服务设置”触发重启。
        </Notice>
      ) : null}

      {data ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <div className="text-xs text-muted-foreground">服务状态</div>
              <div className="mt-2 flex items-center gap-2">
                <Badge tone={data.agent_ready ? "ok" : "error"}>
                  {data.agent_ready ? "后端已就绪" : "诊断模式（无分析后端）"}
                </Badge>
              </div>
              <div className="mt-2 text-xs text-muted-foreground">
                版本 {data.version} · 已运行 {formatDuration(data.uptime_seconds)}
              </div>
            </Card>

            <Card>
              <div className="text-xs text-muted-foreground">监听端点</div>
              <div className="mt-2 font-mono text-sm font-medium">
                {data.listen.host}:{data.listen.port}
              </div>
              <div className="mt-2 text-xs text-muted-foreground">
                {data.listen.admin_port
                  ? `独立管理端口：${data.listen.admin_port}`
                  : "单端口同时提供管理页与 /mcp"}
                {data.container ? "；这是容器内端口，外部请用 docker -p 映射的宿主端口访问" : ""}
              </div>
            </Card>

            <Card>
              <div className="text-xs text-muted-foreground">分析任务</div>
              <div className="mt-2 text-lg font-semibold">
                {data.runs.active ?? 0} <span className="text-xs font-normal text-muted-foreground">进行中</span>
              </div>
              <div className="mt-1 text-xs text-muted-foreground">
                累计 {data.runs.total ?? 0} 次 · 有效令牌 {data.tokens} 个
              </div>
            </Card>

            <Card>
              <div className="text-xs text-muted-foreground">数据目录剩余空间</div>
              <div className="mt-2 text-lg font-semibold">{formatBytes(data.disk.free)}</div>
              <div className="mt-1 text-xs text-muted-foreground">
                共 {formatBytes(data.disk.total)}（已用 {formatBytes(data.disk.used)}）
              </div>
            </Card>
          </div>

          <Card
            title="MCP 接入信息"
            description="把下面的地址和 Bearer 令牌填入外部 MCP 客户端，或直接使用本页的“MCP 测试台”发起分析。"
            actions={
              <div className="flex gap-2">
                <Button size="sm" onClick={() => onNavigate("tokens")}>
                  管理令牌
                </Button>
                <Button size="sm" variant="primary" onClick={() => onNavigate("console")}>
                  打开 MCP 测试台
                </Button>
              </div>
            }
          >
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-background px-3 py-2">
                <div className="min-w-0">
                  <div className="text-muted-foreground">Streamable HTTP 端点（无状态 JSON）</div>
                  <div className="mt-0.5 break-all font-mono text-sm">{mcpUrl || "/mcp"}</div>
                </div>
                <CopyButton text={mcpUrl} label="复制地址" />
              </div>

              {!data.connection.public_base_url_configured ? (
                <div className="text-muted-foreground">
                  当前地址根据本次浏览请求自动推导；若经由反向代理或端口映射暴露，可在“服务设置”里显式填写外部访问地址。
                </div>
              ) : null}

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="font-medium">客户端配置示例</span>
                  <CopyButton text={clientConfigSnippet} label="复制配置" />
                </div>
                <pre className="overflow-x-auto rounded-md border bg-background p-3 font-mono text-xs leading-5">
                  {clientConfigSnippet}
                </pre>
              </div>
            </div>
          </Card>

          <Card title="运行目录与归属">
            <dl className="grid gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">数据目录（唯一持久化根）</dt>
                <dd className="mt-1 break-all font-mono">{data.data_dir}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">内部配置归属账户</dt>
                <dd className="mt-1 font-mono">{data.owner}</dd>
              </div>
            </dl>
          </Card>
        </>
      ) : null}
    </div>
  );
}
