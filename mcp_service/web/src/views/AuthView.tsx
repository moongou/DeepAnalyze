import type { FormEvent } from "react";
import { useState } from "react";
import { Lock, ShieldCheck } from "lucide-react";
import { api, errorMessage } from "../lib/api";
import { Button, Card, Field, Input, Notice } from "../components/ui";

export function AuthView({
  configured,
  version,
  onAuthenticated,
}: {
  configured: boolean;
  version: string;
  onAuthenticated: () => void;
}) {
  const [setupToken, setSetupToken] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [doneSetup, setDoneSetup] = useState(false);

  const isSetup = !configured && !doneSetup;

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (isSetup && password !== confirm) {
      setError("两次输入的口令不一致。");
      return;
    }
    setBusy(true);
    try {
      if (isSetup) {
        await api.post("/setup", { setup_token: setupToken.trim(), password });
        setDoneSetup(true);
        await api.post("/login", { password });
      } else {
        await api.post("/login", { password });
      }
      onAuthenticated();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-background">
      <div className="w-full max-w-md space-y-4">
        <div className="text-center space-y-1">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg border bg-card">
            {isSetup ? <ShieldCheck className="h-5 w-5" /> : <Lock className="h-5 w-5" />}
          </div>
          <h1 className="text-lg font-semibold">DeepAnalyze MCP 服务管理</h1>
          <p className="text-xs text-muted-foreground">版本 {version}</p>
        </div>

        <Card
          title={isSetup ? "首次初始化管理员口令" : "管理员登录"}
          description={
            isSetup
              ? "输入安装完成时显示的一次性设置令牌，设定管理员口令。"
              : "登录管理页以配置内网大模型、数据源、访问令牌并测试 MCP 服务。"
          }
        >
          <form onSubmit={handleSubmit} className="space-y-4">
            {error ? <Notice tone="error">{error}</Notice> : null}
            {isSetup ? (
              <Field
                label="一次性设置令牌"
                required
                hint="见安装结束时的提示或启动日志；也可打开数据目录下的 service/setup.token 文件，复制其中 token 字段的值"
              >
                <Input
                  value={setupToken}
                  onChange={(e) => setSetupToken(e.target.value)}
                  placeholder="粘贴一次性令牌"
                  autoComplete="off"
                  required
                />
              </Field>
            ) : null}

            <Field label={isSetup ? "管理员口令（至少 8 位）" : "管理员口令"} required>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={isSetup ? "请输入至少 8 位口令" : "请输入管理员口令"}
                autoComplete={isSetup ? "new-password" : "current-password"}
                required
              />
            </Field>

            {isSetup ? (
              <Field label="确认管理员口令" required>
                <Input
                  type="password"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  placeholder="再次输入口令"
                  autoComplete="new-password"
                  required
                />
              </Field>
            ) : null}

            <Button type="submit" variant="primary" className="w-full" disabled={busy}>
              {busy ? "正在提交…" : isSetup ? "完成初始化并登录" : "登录"}
            </Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
