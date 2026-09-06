"use client";

/**
 * 容器/宿主机网络衔接问题的 docker 修复命令工具。
 *
 * 后端在识别到「容器与宿主机端口/网络衔接」类错误时，会把可执行的 docker 修复命令
 * 以 `[[DOCKER_FIX]] ... [[/DOCKER_FIX]]` 标记附加在错误文本末尾。这里负责解析该标记、
 * 复制命令到剪贴板，并通过全局事件把修复弹窗推给界面。
 */

export interface DockerFixPayload {
  /** 简短标题，例如「数据库连接失败」 */
  title: string;
  /** 干净的问题说明（已剥离 docker 修复命令标记） */
  message: string;
  /** 可在宿主机终端直接执行的命令（每项一行，`#` 开头为说明/占位符提示） */
  commands: string[];
}

const DOCKER_FIX_RE = /\[\[DOCKER_FIX\]\]\n([\s\S]*?)\[\[\/DOCKER_FIX\]\]/;

export function parseDockerFix(
  message: string,
): { cleanMessage: string; commands: string[] } {
  if (!message) return { cleanMessage: message, commands: [] };
  const match = message.match(DOCKER_FIX_RE);
  if (!match) return { cleanMessage: message, commands: [] };
  const commands = match[1]
    .split("\n")
    .map((line) => line.replace(/\s+$/, ""))
    .filter((line) => line.trim().length > 0);
  const cleanMessage = message
    .replace(DOCKER_FIX_RE, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return { cleanMessage, commands };
}

type DockerFixListener = (payload: DockerFixPayload) => void;

let dockerFixListener: DockerFixListener | null = null;

export function subscribeDockerFix(listener: DockerFixListener): () => void {
  dockerFixListener = listener;
  return () => {
    if (dockerFixListener === listener) dockerFixListener = null;
  };
}

export function notifyDockerFix(payload: DockerFixPayload): void {
  if (dockerFixListener) {
    dockerFixListener(payload);
  }
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (
      typeof navigator !== "undefined" &&
      navigator.clipboard &&
      typeof navigator.clipboard.writeText === "function"
    ) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // 回退到 execCommand 方案
  }
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.top = "0";
    textarea.style.left = "0";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    textarea.setSelectionRange(0, textarea.value.length);
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}
