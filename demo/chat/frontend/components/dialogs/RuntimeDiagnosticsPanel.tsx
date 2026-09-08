"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { getStoredAuthToken } from "@/lib/auth";

type Diagnostics = {
  version: string; architecture: string; os: string; python: string;
  container: boolean; offline: boolean;
  checks: { name: string; status: string; message: string }[];
  notes: string[];
};

export function RuntimeDiagnosticsPanel() {
  const [data, setData] = useState<Diagnostics | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const diagnose = async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const token = getStoredAuthToken();
    setData(null); setError(""); setLoading(true);
    try {
      if (!token) throw new Error("请先登录后执行诊断。");
      const response = await fetch("/v1/runtime-diagnostics", {
        headers: { Authorization: `Bearer ${token}` }, signal: controller.signal,
      });
      if (!response.ok) throw new Error(response.status === 429 ? "诊断过于频繁，请稍后重试。" : "诊断失败，请确认登录状态与服务连接。");
      const result = await response.json();
      if (controller.signal.aborted || getStoredAuthToken() !== token) return;
      if (!result.success || !Array.isArray(result.data?.checks)) throw new Error("诊断结果格式异常。");
      setData(result.data);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "诊断失败。");
    } finally {
      if (request.current === controller) setLoading(false);
    }
  };

  return <div className="space-y-4 py-4">
    <p className="text-sm text-muted-foreground">检查本地依赖、架构、离线状态及持久化存储。不会控制 Docker 或访问外网。</p>
    <Button onClick={diagnose} disabled={loading}>{loading ? "正在检查…" : "检查 Docker / 离线运行环境"}</Button>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {data && <div aria-live="polite" className="space-y-4">
      <p className="text-sm">版本 {data.version} · {data.os} / {data.architecture} · Python {data.python} · {data.container ? "容器环境" : "本机环境"} · {data.offline ? "离线模式" : "未启用离线模式"}</p>
      <div className="overflow-x-auto"><table className="w-full text-left text-sm">
        <thead><tr className="border-b"><th className="p-2">检查项</th><th className="p-2">状态</th><th className="p-2">结果与处理建议</th></tr></thead>
        <tbody>{data.checks.map(check => <tr key={check.name} className="border-b">
          <td className="p-2">{check.name}</td><td className="p-2">{check.status === "ok" ? "正常" : check.status === "error" ? "异常" : "需检查"}</td><td className="p-2">{check.message}</td>
        </tr>)}</tbody>
      </table></div>
      <ul className="list-disc space-y-2 pl-5 text-sm text-muted-foreground">{data.notes.map(note => <li key={note}>{note}</li>)}</ul>
    </div>}
  </div>;
}
