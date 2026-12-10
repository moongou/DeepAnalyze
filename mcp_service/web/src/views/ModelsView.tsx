import { useEffect, useState } from "react";
import { CheckCircle2, Plus, RefreshCw, Search, Trash2, Zap } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import type { ModelConfig, ModelProvider, TestResult } from "../lib/types";
import { Badge, Button, Card, EmptyState, Field, Input, Notice, PageHeader, Select } from "../components/ui";

const ROLE_LABELS: { key: string; name: string; desc: string }[] = [
  { key: "analysis", name: "分析模型", desc: "执行数据分析、代码生成与报告撰写的主模型（必填）" },
  { key: "parsing", name: "解析模型", desc: "整理“表业务描述”用的模型（可选；没有单独配置时改用分析模型）" },
];

const PROVIDER_TYPES = [
  { value: "openai_compatible", label: "OpenAI 兼容接口（推荐）" },
  { value: "deepseek", label: "DeepSeek" },
  { value: "qwen", label: "通义千问 / DashScope" },
  { value: "zhipu", label: "智谱 GLM" },
  { value: "openai", label: "OpenAI" },
];

function emptyProvider(): ModelProvider {
  return {
    id: `provider-${Date.now().toString(36)}`,
    providerType: "openai_compatible",
    label: "",
    baseUrl: "",
    model: "",
    apiKey: "",
    headers: {},
  };
}

export function ModelsView() {
  const [config, setConfig] = useState<ModelConfig | null>(null);
  const [role, setRole] = useState("analysis");
  const [editing, setEditing] = useState<ModelProvider | null>(null);
  const [editingNew, setEditingNew] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ tone: "ok" | "error" | "neutral"; text: string } | null>(null);
  const [discovered, setDiscovered] = useState<string[]>([]);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const resp = await api.get<{ config: ModelConfig }>("/models");
      setConfig(resp.config);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const currentRole = config?.roles?.[role] ?? { providers: [], selected_id: "" };

  async function persistRole(nextProviders: ModelProvider[], selectedId: string) {
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const resp = await api.put<{ config: ModelConfig }>("/models", {
        roles: {
          [role]: {
            providers: nextProviders,
            selected_id: selectedId,
          },
        },
      });
      setConfig(resp.config);
      setNotice({ tone: "ok", text: "模型配置已保存。" });
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveEditing() {
    if (!editing) return;
    if (!editing.baseUrl.trim() || !editing.model.trim()) {
      setError("请填写接口地址（Base URL）和模型名称。");
      return;
    }
    const clean: ModelProvider = {
      ...editing,
      label: editing.label.trim() || editing.model.trim(),
      baseUrl: editing.baseUrl.trim(),
      model: editing.model.trim(),
      apiKey: editing.apiKey.trim(),
    };
    const exists = currentRole.providers.some((p) => p.id === clean.id);
    const nextList = exists
      ? currentRole.providers.map((p) => (p.id === clean.id ? clean : p))
      : [...currentRole.providers, clean];
    const nextSelected = currentRole.selected_id || clean.id;
    if (await persistRole(nextList, nextSelected)) {
      setEditing(null);
      setEditingNew(false);
      setDiscovered([]);
    }
  }

  async function handleSelect(id: string) {
    await persistRole(currentRole.providers, id);
  }

  async function handleDelete(id: string) {
    if (!window.confirm("确定删除该模型配置吗？")) return;
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const resp = await api.post<{ config: ModelConfig }>("/models/delete", { id, role });
      setConfig(resp.config);
      if (editing?.id === id) setEditing(null);
      setNotice({ tone: "ok", text: "模型配置已删除。" });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleTest(provider: ModelProvider) {
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const resp = await api.post<TestResult>("/models/test", { config: provider, role });
      setNotice({
        tone: resp.success ? "ok" : "error",
        text: resp.message || (resp.success ? "连通测试成功。" : "连通测试失败。"),
      });
    } catch (err) {
      setNotice({ tone: "error", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  async function handleDiscover() {
    if (!editing || !editing.baseUrl.trim()) {
      setError("请先填写接口地址（Base URL）。");
      return;
    }
    setBusy(true);
    setError("");
    setNotice(null);
    try {
      const resp = await api.post<{ success?: boolean; models?: string[]; message?: string }>("/models/discover", {
        config: editing,
      });
      const list = Array.isArray(resp.models) ? resp.models : [];
      setDiscovered(list);
      setNotice({
        tone: list.length ? "ok" : "neutral",
        text: list.length ? `获取到 ${list.length} 个可用模型。` : resp.message || "接口未返回模型列表，请手动填写模型名。",
      });
    } catch (err) {
      setNotice({ tone: "error", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="内网大模型配置"
        description="配置 OpenAI 兼容的内网大模型接口。密钥在服务端加密保存，页面仅显示占位符，修改其他字段留空占位符即可保持原密钥不变。"
        actions={
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                setEditing(emptyProvider());
                setEditingNew(true);
                setDiscovered([]);
                setError("");
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              新增模型
            </Button>
          </div>
        }
      />

      <div className="flex flex-wrap gap-2">
        {ROLE_LABELS.map((item) => (
          <Button
            key={item.key}
            size="sm"
            variant={role === item.key ? "primary" : "secondary"}
            onClick={() => {
              setRole(item.key);
              setEditing(null);
              setDiscovered([]);
            }}
          >
            {item.name}
          </Button>
        ))}
      </div>

      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone={notice.tone}>{notice.text}</Notice> : null}

      {editing ? (
        <Card
          title={editingNew ? `新增${ROLE_LABELS.find((r) => r.key === role)?.name}` : `编辑：${editing.label || editing.model}`}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="显示名称">
              <Input
                value={editing.label}
                onChange={(e) => setEditing({ ...editing, label: e.target.value })}
                placeholder="例如：内网 DeepSeek / Qwen"
              />
            </Field>
            <Field label="协议类型">
              <Select
                value={editing.providerType}
                onChange={(e) => setEditing({ ...editing, providerType: e.target.value })}
              >
                {PROVIDER_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="接口地址（Base URL）" required hint="通常以 /v1 结尾，例如 http://10.0.0.10:8000/v1">
              <Input
                value={editing.baseUrl}
                onChange={(e) => setEditing({ ...editing, baseUrl: e.target.value })}
                placeholder="http://<内网地址>/v1"
              />
            </Field>
            <Field label="API Key" hint="若内网服务不校验密钥可填 EMPTY；编辑已有项保持 __KEEP__ 不修改原密钥">
              <Input
                type="password"
                value={editing.apiKey}
                onChange={(e) => setEditing({ ...editing, apiKey: e.target.value })}
                placeholder="sk-... 或 EMPTY"
              />
            </Field>
            <Field label="模型名称（model）" required>
              <div className="flex gap-2">
                <Input
                  value={editing.model}
                  onChange={(e) => setEditing({ ...editing, model: e.target.value })}
                  placeholder="例如：Qwen2.5-72B-Instruct"
                />
                <Button size="sm" onClick={() => void handleDiscover()} disabled={busy} title="从 /models 接口拉取模型列表">
                  <Search className="h-3.5 w-3.5" />
                  拉取
                </Button>
              </div>
            </Field>
            {discovered.length > 0 ? (
              <Field label="选择已拉取的模型">
                <Select
                  value={editing.model}
                  onChange={(e) => setEditing({ ...editing, model: e.target.value })}
                >
                  <option value="">-- 请选择 --</option>
                  {discovered.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" onClick={() => void handleSaveEditing()} disabled={busy}>
              保存
            </Button>
            <Button onClick={() => void handleTest(editing)} disabled={busy}>
              <Zap className="h-3.5 w-3.5" />
              测试连通
            </Button>
            <Button variant="ghost" onClick={() => setEditing(null)}>
              取消
            </Button>
          </div>
        </Card>
      ) : null}

      <Card
        title={ROLE_LABELS.find((r) => r.key === role)?.name}
        description={ROLE_LABELS.find((r) => r.key === role)?.desc}
      >
        {currentRole.providers.length === 0 ? (
          <EmptyState text="尚未配置该角色的模型，点击右上角“新增模型”添加。" />
        ) : (
          <div className="space-y-2.5">
            {currentRole.providers.map((provider) => {
              const selected = provider.id === currentRole.selected_id;
              return (
                <div
                  key={provider.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-background p-3"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-sm">{provider.label || provider.model}</span>
                      {selected ? <Badge tone="ok">当前启用</Badge> : null}
                      <Badge>{provider.providerType}</Badge>
                    </div>
                    <div className="break-all font-mono text-xs text-muted-foreground">
                      {provider.model} · {provider.baseUrl}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {!selected ? (
                      <Button size="sm" variant="primary" onClick={() => void handleSelect(provider.id)} disabled={busy}>
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        设为当前
                      </Button>
                    ) : null}
                    <Button size="sm" onClick={() => void handleTest(provider)} disabled={busy}>
                      <Zap className="h-3.5 w-3.5" />
                      测试
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => {
                        setEditing({ ...provider });
                        setEditingNew(false);
                        setDiscovered([]);
                      }}
                    >
                      编辑
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => void handleDelete(provider.id)} disabled={busy}>
                      <Trash2 className="h-3.5 w-3.5 text-destructive" />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}
