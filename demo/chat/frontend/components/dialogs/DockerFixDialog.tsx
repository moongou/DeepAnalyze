"use client";

import { useEffect, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Check, Copy, Terminal, X } from "lucide-react";
import {
  copyTextToClipboard,
  subscribeDockerFix,
  type DockerFixPayload,
} from "@/lib/dockerFix";

function DockerFixDialog({
  payload,
  onClose,
}: {
  payload: DockerFixPayload | null;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const commandText = payload ? payload.commands.join("\n") : "";

  useEffect(() => {
    if (!payload) return;
    setCopied(false);
    // 打开弹窗时自动尝试复制，用户可直接打开终端粘贴
    void copyTextToClipboard(commandText).then((ok) => setCopied(ok));
  }, [payload, commandText]);

  const handleCopy = async () => {
    const ok = await copyTextToClipboard(commandText);
    setCopied(ok);
  };

  return (
    <Dialog
      open={!!payload}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent className="max-w-2xl max-h-[82vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base">
            <Terminal className="h-5 w-5 text-amber-500 shrink-0" />
            检测到容器/宿主机网络问题，已生成修复命令
          </DialogTitle>
          <DialogDescription className="whitespace-pre-wrap text-left text-sm leading-relaxed">
            {payload?.message}
          </DialogDescription>
        </DialogHeader>

        <div className="rounded-lg bg-zinc-950 p-4 text-zinc-100 shadow-inner">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs text-zinc-400">
              请在宿主机终端粘贴执行（<code>#</code> 开头的为说明，<code>&lt;...&gt;</code> 为需替换的占位符）
            </span>
          </div>
          <pre className="whitespace-pre-wrap break-words font-mono text-[13px] leading-relaxed">
            {commandText}
          </pre>
        </div>

        <DialogFooter className="gap-2 sm:justify-end">
          <Button variant="outline" onClick={onClose}>
            <X className="mr-2 h-4 w-4" />
            关闭
          </Button>
          <Button onClick={handleCopy}>
            {copied ? (
              <Check className="mr-2 h-4 w-4" />
            ) : (
              <Copy className="mr-2 h-4 w-4" />
            )}
            {copied ? "已复制，去终端粘贴" : "复制命令"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * 全局挂载点：订阅 docker 修复事件并渲染弹窗。
 * 在主界面组件中挂载一次即可，任何地方调用 notifyDockerFix 都会弹出。
 */
export function DockerFixHost() {
  const [payload, setPayload] = useState<DockerFixPayload | null>(null);

  useEffect(() => {
    return subscribeDockerFix((next) => setPayload(next));
  }, []);

  return <DockerFixDialog payload={payload} onClose={() => setPayload(null)} />;
}
