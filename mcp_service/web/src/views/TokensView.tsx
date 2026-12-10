import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { KeyRound, Plus, RefreshCw, ShieldAlert, Terminal, Trash2 } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import { formatTime } from "../lib/format";
import { saveConsoleToken } from "../lib/mcp";
import type { CreatedToken, TokenRecord } from "../lib/types";
import { Badge, Button, Card, CopyButton, EmptyState, Field, Input, Notice, PageHeader } from "../components/ui";

export function TokensView({ onUseInConsole }: { onUseInConsole: (token: string) => void }) {
  const [tokens, setTokens] = useState<TokenRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [name, setName] = useState("");
  const [days, setDays] = useState("");
  const [created, setCreated] = useState<CreatedToken | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwNotice, setPwNotice] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const resp = await api.get<{ tokens: TokenRecord[] }>("/tokens");
      setTokens(resp.tokens ?? []);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("请填写令牌名称（便于区分调用方）。");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const payload: { name: string; expires_in_days?: number } = { name: name.trim() };
      if (days.trim()) {
        const parsed = Number(days.trim());
        if (!Number.isInteger(parsed) || parsed <= 0) {
          throw new Error("有效天数必须是正整数。");
        }
        payload.expires_in_days = parsed;
      }
      const resp = await api.post<CreatedToken>("/tokens", payload);
      setCreated(resp);
      saveConsoleToken(resp.token);
      setName("");
      setDays("");
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(id: string) {
    if (!window.confirm("撤销后该令牌立即失效，确定继续吗？")) return;
    setBusy(true);
    setError("");
    try {
      await api.post(`/tokens/${encodeURIComponent(id)}/revoke`);
      setNotice("令牌已撤销。");
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(id: string) {
    if (!window.confirm("确定彻底删除该令牌记录吗？")) return;
    setBusy(true);
    setError("");
    try {
      await api.delete(`/tokens/${encodeURIComponent(id)}`);
      setNotice("令牌记录已删除。");
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handlePasswordChange(event: FormEvent) {
    event.preventDefault();
    setPwNotice(null);
    if (newPassword !== confirmPassword) {
      setPwNotice({ tone: "error", text: "两次输入的新口令不一致。" });
      return;
    }
    setBusy(true);
    try {
      const resp = await api.post<{ message?: string }>("/password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPwNotice({ tone: "ok", text: resp.message || "口令已更新。" });
    } catch (err) {
      setPwNotice({ tone: "error", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  const now = Date.now() / 1000;

  return (
    <div className="space-y-5">
      <PageHeader
        title="访问令牌与口令"
        description="MCP 访问令牌仅用于调用 /mcp 与下载分析文件，不能登录管理页；服务端只保存哈希，明文只在创建时展示一次。"
        actions={
          <Button size="sm" onClick={() => void load()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </Button>
        }
      />

      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone="ok">{notice}</Notice> : null}

      {created ? (
        <Notice tone="warn" className="space-y-2">
          <div className="font-semibold">新令牌已创建（{created.record.name}），请立即妥善保存，刷新页面后无法再次查看明文：</div>
          <div className="flex flex-wrap items-center gap-2 rounded border bg-background px-2.5 py-2 font-mono text-xs text-foreground">
            <span className="break-all flex-1">{created.token}</span>
            <CopyButton text={created.token} label="复制令牌" />
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                saveConsoleToken(created.token);
                onUseInConsole(created.token);
              }}
            >
              <Terminal className="h-3.5 w-3.5" />
              在 MCP 测试台中使用
            </Button>
          </div>
        </Notice>
      ) : null}

      <Card title="创建 MCP 访问令牌">
        <form onSubmit={handleCreate} className="grid gap-3 sm:grid-cols-12 items-end">
          <div className="sm:col-span-6">
            <Field label="令牌名称" required>
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="例如：内网管理端 / 测试客户端"
              />
            </Field>
          </div>
          <div className="sm:col-span-3">
            <Field label="有效天数（留空不过期）">
              <Input
                type="number"
                min={1}
                value={days}
                onChange={(e) => setDays(e.target.value)}
                placeholder="如 90"
              />
            </Field>
          </div>
          <div className="sm:col-span-3">
            <Button type="submit" variant="primary" className="w-full" disabled={busy}>
              <Plus className="h-3.5 w-3.5" />
              生成令牌
            </Button>
          </div>
        </form>
      </Card>

      <Card title={`现有令牌（${tokens.length}）`}>
        {tokens.length === 0 ? (
          <EmptyState text="尚未创建任何访问令牌。" />
        ) : (
          <div className="space-y-2">
            {tokens.map((record) => {
              const expired = record.expires_at != null && record.expires_at <= now;
              const revoked = record.revoked_at != null;
              const active = !revoked && !expired;
              return (
                <div
                  key={record.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-background p-3 text-xs"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
                      <span className="font-medium text-sm">{record.name}</span>
                      <Badge tone={active ? "ok" : "error"}>
                        {revoked ? "已撤销" : expired ? "已过期" : "有效"}
                      </Badge>
                    </div>
                    <div className="text-muted-foreground font-mono">
                      ID: {record.id} · 创建：{formatTime(record.created_at)}
                      {record.expires_at ? ` · 过期：${formatTime(record.expires_at)}` : " · 永久有效"}
                      {record.last_used_at ? ` · 最近使用：${formatTime(record.last_used_at)}` : " · 尚未使用"}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {active ? (
                      <Button size="sm" onClick={() => void handleRevoke(record.id)} disabled={busy}>
                        <ShieldAlert className="h-3.5 w-3.5" />
                        撤销
                      </Button>
                    ) : null}
                    <Button size="sm" variant="ghost" onClick={() => void handleDelete(record.id)} disabled={busy}>
                      <Trash2 className="h-3.5 w-3.5 text-destructive" />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <Card title="修改管理员口令" description="更新后，其他已登录的管理页会话将立即失效。">
        <form onSubmit={handlePasswordChange} className="space-y-3 max-w-md">
          {pwNotice ? <Notice tone={pwNotice.tone}>{pwNotice.text}</Notice> : null}
          <Field label="当前口令" required>
            <Input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
          </Field>
          <Field label="新口令（至少 8 位）" required>
            <Input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
              required
            />
          </Field>
          <Field label="确认新口令" required>
            <Input
              type="password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              autoComplete="new-password"
              required
            />
          </Field>
          <Button type="submit" variant="primary" disabled={busy}>
            更新口令
          </Button>
        </form>
      </Card>
    </div>
  );
}
