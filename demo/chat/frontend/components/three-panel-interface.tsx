"use client";
import { normalizeWorkspaceFileUrl as normalizeArtifactUrl, workspaceFetchUrl } from "@/lib/workspace-file-url";
import { isCurrentAnalysisCallback } from "@/lib/analysis-activity-clock";
import { buildAnalysisRetry, createAnalysisRetryContext, type AnalysisRetryContext } from "@/lib/analysis-retry";
import { buildTaskSelectionSubmission } from "@/lib/task-selection-submit";
import { OfficeFilePreview } from "@/components/office-file-preview";
import { AboutDialog } from "@/components/dialogs/AboutDialog";
import { isOfficePreview } from "@/lib/office-preview";
import { datasetRelativePath } from "@/lib/dataset-preview";
import { extractStreamingDelta, extractStreamingError } from "@/lib/streaming-delta";
import { useUserWorkspace } from "@/hooks/useUserWorkspace";
import { UserWorkspaceDialog } from "@/components/dialogs/UserWorkspaceDialog";
import { workspaceArtifacts } from "@/lib/workspace-artifact-list";
import type { UserWorkspaceEntry } from "@/lib/user-workspace";

import type React from "react";
import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { zipSync, type Zippable } from "fflate";
import {
  oneDark,
  oneLight,
} from "react-syntax-highlighter/dist/esm/styles/prism";
import Editor from "@monaco-editor/react";
import { useState, useRef, useEffect, useCallback, useMemo, memo } from "react";
import { configureMonaco } from "@/lib/monaco-config";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { API_URLS, API_CONFIG, MODEL_CONFIG_ROLE_OPTIONS, MODEL_PROVIDER_PRESETS, STARTUP_MODE, cloneModelProviderConfig, stringifyModelHeaders, parseModelHeadersInput, isLikelyLocalModelBaseUrl, isModelProviderEnabled, getModelConnectionDot, getModelProviderFamilyLabel, type ModelConfigRole, type ModelConnectionStatus, type ModelProviderConfig, type ModelProviderRoleState, type ModelProviderRoles, type StartupMode } from "@/lib/config";
import { cn } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  ResizablePanelGroup,
  ResizablePanel,
  ResizableHandle,
} from "@/components/ui/resizable";
import {
  Send,
  Plus,
  Sparkles,
  User,
  KeyRound,
  History,
  LogOut,
  Info,
  Paperclip,
  X,
  Check,
  Copy,
  Edit,
  FileText,
  ImageIcon,
  ChevronDown,
  ChevronRight,
  Trash2,
  Database,
  Download,
  Play,
  Save,
  FolderOpen,
  RefreshCw,
  Moon,
  Sun,
  Upload,
  Terminal,
  BookOpen,
  Bot,
  Languages,
  GitBranch,
  ListTree,
  Eraser,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Square,
  Code2,
  Workflow,
} from "lucide-react";
import { Textarea } from "@/components/ui/textarea";
import { setToastPlacementScope, useToast } from "@/hooks/use-toast";
import { useAuth } from "@/hooks/useAuth";
import { useDatabase, normalizeDbType as normalizeDbTypeForRequest, getDefaultPort as getDefaultPortForDbType } from "@/hooks/useDatabase";
import { useProjects } from "@/hooks/useProjects";
import { useKnowledgeBase } from "@/hooks/useKnowledgeBase";
import { useWorkspace } from "@/hooks/useWorkspace";
import { isSuperUserUsername } from "@/lib/userRoles";
import { getStoredAuthToken } from "@/lib/auth";
import { AgentIntroDialog } from "@/components/dialogs/AgentIntroDialog";
import { SideGuidanceDialog } from "@/components/dialogs/SideGuidanceDialog";
import { isAnalysisCancelled } from "@/lib/analysis-stream";
import { TaskTreeDialog, type TaskTreeNode, parseTaskTreeContent } from "@/components/dialogs/TaskTreeDialog";
import { collectTaskIds, moveTaskInTree, promoteTaskInTree, demoteTaskInTree } from "@/lib/task-tree";
import { parseDataDictionaryContent } from "@/components/dialogs/DataDictionaryDialog";
import { ProjectSaveDialog } from "@/components/dialogs/ProjectSaveDialog";
import { ProjectManagerDialog } from "@/components/dialogs/ProjectManagerDialog";
import { BackupRestoreDialog } from "@/components/dialogs/BackupRestoreDialog";
import { AuthDialog } from "@/components/dialogs/AuthDialog";
import { LogoutConfirmDialog } from "@/components/dialogs/LogoutConfirmDialog";
import { DatabaseDialog } from "@/components/dialogs/DatabaseDialog";
import { YutuPanel } from "@/components/dialogs/YutuPanel";
import { SimpleSettingsDialog } from "@/components/dialogs/SimpleSettingsDialog";
import { KnowledgeSettingsDialog } from "@/components/dialogs/KnowledgeSettingsDialog";
import {
  SystemSettingsDialog,
  type KnowledgeConnectorConfig,
  type KnowledgeConnectorDiscoveryMap,
  type SystemSettingsTab,
} from "@/components/dialogs/SystemSettingsDialog";
import { CaseFindingSettingsPanel } from "@/components/dialogs/CaseFindingSettingsPanel";
import { type DataDictionaryKnowledgeEntry } from "@/components/dialogs/DataDictionarySettingsPanel";
import {
  type MarketplaceCatalog,
  type MarketplaceInstallOptions,
  type MarketplaceItem,
  type MarketplaceItemType,
  type MarketplaceSkillDraft,
} from "@/components/dialogs/MarketplaceSettingsPanel";
import { DatabaseRelationshipDialog } from "@/components/dialogs/DatabaseRelationshipDialog";
import {
  type AnalysisHistoryEvent,
  type AnalysisHistoryRunSummary,
  type AnalysisHistorySettings,
} from "@/components/dialogs/AnalysisHistorySettingsPanel";
import { AnalysisRuntimeSidebar } from "@/components/dialogs/AnalysisRuntimeSidebar";
import { DockerFixHost } from "@/components/dialogs/DockerFixDialog";
import { FileIcon, defaultStyles } from "react-file-icon";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Checkbox } from "@/components/ui/checkbox";

interface Message {
  id: string;
  content: string;
  sender: "user" | "ai";
  timestamp: Date;
  attachments?: FileAttachment[];
  localOnly?: boolean;
  conversationMode?: "analysis" | "chat";
}

const WELCOME_MESSAGE_CONTENT = "您好！很高兴和您一起运用大数据开展海关风险分析。我将按您的分析目标和要求，协助您深入分析进出口业务数据，运用规律分析、统计分析、对比分析、关联分析等方法，开展多角度逻辑推理，协助您挖掘走私违规、逃证逃税及违反安全准入等潜在风险，维护贸易秩序。指定数据源，提出分析目标、要求，让我们开始深度洞察。";
const STREAM_STARTING_STATUS = "<Analyze>\n已接收分析任务，正在准备数据上下文、模型请求和执行环境。后续每个分析、代码执行、文件生成步骤会在这里持续显示。\n</Analyze>\n";
const STREAM_EMPTY_FALLBACK = "<Answer>\n本次分析请求已结束，但没有收到可展示的模型输出。请检查模型服务、网络连接和后端分析历史；系统已避免让主显示区域继续保持空白。\n</Answer>\n";
// 远端模型连续 120 秒没有任何新内容回传时，判定为卡住并弹出「重试/取消」对话框
const LLM_STALL_TIMEOUT_MS = 120000;
const LLM_STALL_MARKER = "__LLM_STALL_TIMEOUT__";

// 读取流式数据块，并在超过 timeoutMs 仍无新数据时以 LLM_STALL_MARKER 抛错，
// 用于检测远端模型「长时间无反馈」卡住。
function readStreamChunkWithTimeout(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  timeoutMs: number,
): Promise<ReadableStreamReadResult<Uint8Array>> {
  return new Promise((resolve, reject) => {
    let timer: number | undefined = window.setTimeout(() => {
      timer = undefined;
      reject(new Error(LLM_STALL_MARKER));
    }, timeoutMs);

    reader.read().then(
      (result) => {
        if (timer !== undefined) window.clearTimeout(timer);
        resolve(result);
      },
      (err) => {
        if (timer !== undefined) window.clearTimeout(timer);
        reject(err);
      },
    );
  });
}

function createWelcomeMessage(id = `welcome-${Date.now()}`): Message {
  return {
    id,
    content: WELCOME_MESSAGE_CONTENT,
    sender: "ai",
    timestamp: new Date(),
    localOnly: true,
  };
}

const REPORT_HEADING_ALIASES: Array<[RegExp, string]> = [
  [/^#\s+(?:DeepAnalyze Analytics Report|Analytics Report|Analysis Report)\s*$/gim, "# 观雨分析报告"],
  [/^#\s+Analysis Workflow\s*$/gim, "# 分析工作流与执行约束"],
  [/^##\s+(?:Executive Summary|Summary)\s*$/gim, "## 执行摘要"],
  [/^##\s+(?:Objective(?:s)?(?:\s*(?:and|&)\s*)?(?:Problem|Question) Definition|Task Objective(?:s)?(?:\s*(?:and|&)\s*)?(?:Problem|Question) Definition)\s*$/gim, "## 研判背景与关键问题"],
  [/^##\s+(?:Methodology|Analysis Method(?:s)?|Process Highlights|Method(?:s)? and Process Highlights)\s*$/gim, "## 分析路径与验证口径"],
  [/^##\s+(?:Formal Report|Main Report Body|Report Body|Formal Analysis Body)\s*$/gim, "## 主体研判正文"],
  [/^##\s+(?:Evidence(?:\s*(?:and|&)\s*)Artifacts|Evidence|Artifacts)\s*$/gim, "## 证据追溯与图表"],
  [/^##\s+(?:Completed Work(?:\s*(?:and|&)\s*)Deliverables|Completed Work|Deliverables)\s*$/gim, "## 完成的工作与交付清单"],
];

const REPORT_METADATA_LINE_PATTERN =
  /^\s*(?:[-*]\s*)?\*\*(报告生成时间|数据来源|分析时间范围|分析对象)(?:[:：])?\*\*\s*(?:[:：])?\s*.*$/;

function normalizeReportDisplayMarkdown(content: string): string {
  let normalized = content;
  for (const [pattern, replacement] of REPORT_HEADING_ALIASES) {
    normalized = normalized.replace(pattern, replacement);
  }

  normalized = normalized
    .split("\n")
    .flatMap((line) => {
      const trimmed = line.trim();
      if (trimmed.startsWith(">") && /\s+(?=>)/.test(trimmed)) {
        return trimmed.split(/\s+(?=>)/g);
      }
      return [line];
    })
    .join("\n");

  const lines = normalized.split("\n");
  const formattedLines: string[] = [];

  lines.forEach((line, index) => {
    const trimmedLine = line.replace(/\s+$/, "");
    if (!REPORT_METADATA_LINE_PATTERN.test(trimmedLine)) {
      formattedLines.push(line);
      return;
    }

    formattedLines.push(`${trimmedLine}  `);

    const nextLine = lines[index + 1]?.replace(/\s+$/, "") || "";
    if (nextLine && !REPORT_METADATA_LINE_PATTERN.test(nextLine)) {
      formattedLines.push("");
    }
  });

  return formattedLines.join("\n");
}

const RAIN_DROP_STYLES = [
  { left: "10%", delay: "0s", duration: "1.08s", height: "18px", opacity: 0.95, blur: "0px" },
  { left: "22%", delay: "0.16s", duration: "0.92s", height: "14px", opacity: 0.7, blur: "0px" },
  { left: "34%", delay: "0.31s", duration: "1.14s", height: "20px", opacity: 0.88, blur: "0px" },
  { left: "48%", delay: "0.09s", duration: "0.86s", height: "12px", opacity: 0.68, blur: "0.2px" },
  { left: "61%", delay: "0.24s", duration: "1.2s", height: "16px", opacity: 0.92, blur: "0px" },
  { left: "73%", delay: "0.12s", duration: "0.97s", height: "15px", opacity: 0.8, blur: "0px" },
  { left: "84%", delay: "0.28s", duration: "1.03s", height: "17px", opacity: 0.86, blur: "0px" },
];

const RAIN_STATUS_SEGMENTS = ["监测预警", "深入洞察", "疾笔成卷"] as const;

const RAIN_STATUS_TEXT_COLORS = [
  { color: "#ef4444", glow: "rgba(239,68,68,0.38)" },
  { color: "#f97316", glow: "rgba(249,115,22,0.36)" },
  { color: "#f59e0b", glow: "rgba(245,158,11,0.36)" },
  { color: "#10b981", glow: "rgba(16,185,129,0.36)" },
  { color: "#3b82f6", glow: "rgba(59,130,246,0.38)" },
  { color: "#06b6d4", glow: "rgba(6,182,212,0.36)" },
  { color: "#6366f1", glow: "rgba(99,102,241,0.38)" },
  { color: "#8b5cf6", glow: "rgba(139,92,246,0.38)" },
  { color: "#d946ef", glow: "rgba(217,70,239,0.38)" },
] as const;

const RAIN_STATUS_MOTION_VARIANTS = [
  { enterX: 24, enterY: 10, exitX: -28, exitY: -8 },
  { enterX: -24, enterY: 11, exitX: 30, exitY: -10 },
  { enterX: 0, enterY: -15, exitX: -22, exitY: 14 },
  { enterX: 0, enterY: 15, exitX: 24, exitY: -14 },
  { enterX: 20, enterY: -12, exitX: -26, exitY: 10 },
  { enterX: -22, enterY: -10, exitX: 26, exitY: 12 },
] as const;

function pickNextRandomIndex(total: number, current: number) {
  if (total <= 1) return 0;
  let next = current;
  while (next === current) {
    next = Math.floor(Math.random() * total);
  }
  return next;
}

function RainStatusPill() {
  const [frameState, setFrameState] = useState({
    frame: 0,
    segmentIndex: 0,
    colorIndex: 0,
    motionIndex: 0,
  });

  useEffect(() => {
    const timer = window.setInterval(() => {
      setFrameState((previous) => ({
        frame: previous.frame + 1,
        segmentIndex: (previous.segmentIndex + 1) % RAIN_STATUS_SEGMENTS.length,
        colorIndex: pickNextRandomIndex(RAIN_STATUS_TEXT_COLORS.length, previous.colorIndex),
        motionIndex: pickNextRandomIndex(RAIN_STATUS_MOTION_VARIANTS.length, previous.motionIndex),
      }));
    }, 1040);

    return () => window.clearInterval(timer);
  }, []);

  const activeText = RAIN_STATUS_SEGMENTS[frameState.segmentIndex];
  const activeColor = RAIN_STATUS_TEXT_COLORS[frameState.colorIndex];
  const activeMotion = RAIN_STATUS_MOTION_VARIANTS[frameState.motionIndex];

  return (
    <div className="relative flex shrink-0 overflow-hidden rounded-[22px] border border-sky-300/80 bg-[linear-gradient(145deg,rgba(239,249,255,0.98),rgba(219,234,254,0.94))] px-3 py-2 text-sky-700 shadow-[0_14px_34px_rgba(14,165,233,0.22)] dark:border-sky-500/45 dark:bg-[linear-gradient(145deg,rgba(8,47,73,0.88),rgba(12,74,110,0.78))] dark:text-sky-100">
      <style jsx>{`
        @keyframes guanyu-rain-fall {
          0% {
            transform: translate3d(5px, -18px, 0) scaleY(0.65);
            opacity: 0;
          }
          18% {
            opacity: 1;
          }
          100% {
            transform: translate3d(-7px, 42px, 0) scaleY(1.22);
            opacity: 0;
          }
        }

        @keyframes guanyu-rain-ripple {
          0% {
            transform: scaleX(0.42);
            opacity: 0;
          }
          32% {
            opacity: 0.52;
          }
          100% {
            transform: scaleX(1.14);
            opacity: 0;
          }
        }

        @keyframes guanyu-cloud-float {
          0%,
          100% {
            transform: translateX(-50%) translateY(0px);
          }
          50% {
            transform: translateX(-50%) translateY(1.5px);
          }
        }

        @keyframes guanyu-text-fly {
          0% {
            opacity: 0;
            transform: translate3d(var(--guanyu-enter-x, 24px), var(--guanyu-enter-y, 10px), 0) scale(0.76);
            letter-spacing: 0.34em;
            filter: saturate(0.72) brightness(0.92);
          }
          18% {
            opacity: 1;
          }
          28% {
            transform: translate3d(0, 0, 0) scale(1.08);
            letter-spacing: 0.18em;
            filter: saturate(1.15) brightness(1.04);
          }
          68% {
            opacity: 1;
            transform: translate3d(0, 0, 0) scale(1);
            letter-spacing: 0.16em;
            filter: saturate(1.08) brightness(1.02);
          }
          100% {
            opacity: 0;
            transform: translate3d(var(--guanyu-exit-x, -28px), var(--guanyu-exit-y, -8px), 0) scale(0.86);
            letter-spacing: 0.3em;
            filter: saturate(1.2) brightness(1.1);
          }
        }
      `}</style>
      <div className="relative h-[50px] w-[110px] shrink-0">
        <div
          className="absolute left-1/2 top-[3px] h-4 w-[52px] -translate-x-1/2 rounded-full bg-gradient-to-b from-white/95 via-sky-100/85 to-sky-200/80 shadow-[0_8px_18px_rgba(125,211,252,0.28)] dark:from-sky-100/30 dark:via-sky-200/20 dark:to-sky-400/18"
          style={{ animation: "guanyu-cloud-float 4s ease-in-out infinite" }}
        />
        <div className="absolute left-[24px] top-[7px] h-5 w-5 rounded-full bg-white/90 blur-[1px] dark:bg-sky-100/35" />
        <div className="absolute right-[24px] top-[8px] h-4 w-4 rounded-full bg-sky-50/85 blur-[1px] dark:bg-sky-100/30" />
        {RAIN_DROP_STYLES.map((drop, index) => (
          <span
            key={`${drop.left}-${index}`}
            className="absolute top-[10px] w-[3px] rounded-full bg-gradient-to-b from-cyan-100 via-sky-400 to-blue-500 shadow-[0_0_12px_rgba(56,189,248,0.45)] dark:from-cyan-100 dark:via-sky-300 dark:to-blue-300"
            style={{
              left: drop.left,
              height: drop.height,
              opacity: drop.opacity,
              filter: `blur(${drop.blur})`,
              animation: `guanyu-rain-fall ${drop.duration} linear infinite`,
              animationDelay: drop.delay,
            }}
          />
        ))}
        <div className="absolute inset-0 flex items-center justify-center overflow-hidden">
          <span
            key={`${activeText}-${frameState.frame}`}
            className="relative inline-flex min-w-[4.8em] items-center justify-center whitespace-nowrap px-0.5 text-center text-[16px] font-black leading-none tracking-[0.16em]"
            style={{
              ["--guanyu-enter-x" as string]: `${activeMotion.enterX}px`,
              ["--guanyu-enter-y" as string]: `${activeMotion.enterY}px`,
              ["--guanyu-exit-x" as string]: `${activeMotion.exitX}px`,
              ["--guanyu-exit-y" as string]: `${activeMotion.exitY}px`,
              color: activeColor.color,
              textShadow: `0 0 14px ${activeColor.glow}, 0 4px 16px rgba(15,23,42,0.14)`,
              animation: "guanyu-text-fly 1.04s cubic-bezier(0.22,1,0.36,1) both",
            }}
          >
            {activeText}
          </span>
        </div>
        <span
          className="absolute inset-x-5 bottom-1.5 h-2 rounded-[999px] bg-[radial-gradient(circle,rgba(56,189,248,0.34),rgba(56,189,248,0.04)_68%,transparent_82%)] dark:bg-[radial-gradient(circle,rgba(125,211,252,0.4),rgba(125,211,252,0.06)_68%,transparent_82%)]"
          style={{ animation: "guanyu-rain-ripple 1.9s ease-out infinite" }}
        />
        <span className="absolute inset-x-6 bottom-1 h-[1px] rounded-full bg-sky-400/25 dark:bg-sky-200/25" />
      </div>
    </div>
  );
}

interface FileAttachment {
  id: string;
  name: string;
  size: number;
  type: string;
  url: string;
}

interface WorkspaceFile {
  name: string;
  size: number;
  extension: string;
  icon: string;
  download_url: string;
  preview_url?: string;
}

const DATA_PROFILE_REPORT_PATTERN = /^Data_Exploration_SKILL_.*\.md$/i;
const DATABASE_CONTEXT_REPORT_PATTERN = /^Database_Context_.*\.md$/i;
const DATA_SOURCE_FILE_EXTENSIONS = new Set([
  "csv",
  "tsv",
  "txt",
  "json",
  "jsonl",
  "xls",
  "xlsx",
  "parquet",
  "feather",
  "orc",
  "db",
  "sqlite",
  "pdf", "doc", "docx", "rtf", "md", "html", "htm", "ofd",
  "ppt", "pptx", "odt", "ods", "odp", "eid",
]);

interface SavedDatabaseConnection {
  id: string;
  dbType: string;
  label: string;
  config: {
    host?: string;
    port?: string;
    user?: string;
    password?: string;
    database: string;
    properties?: string;
    region?: string;
    use_env_credentials?: boolean;
    tunnel_endpoint?: string;
    logview_host?: string;
    quota_name?: string;
    endpoint_mode?: string;
    schema?: string;
  };
}

interface DataSourceSelectionState {
  selectedDbSourceIds: string[];
  allowFilesOnly: boolean;
  generateContext: boolean;
}

type WorkspaceNode = {
  name: string;
  path: string; // relative path
  is_dir: boolean;
  size?: number;
  extension?: string;
  icon?: string;
  download_url?: string;
  modified?: string;
  children?: WorkspaceNode[];
  is_generated?: boolean; // 标识是否为代码生成的文件或文件夹
  is_converted?: boolean; // 标识是否为 UTF-8 编码转换后的文件
};

type OutputCategoryId = "reports" | "charts" | "data" | "context" | "other";

type WorkspaceOutputFile = WorkspaceFile & {
  path: string;
  category: OutputCategoryId;
  isGenerated: boolean;
};

const OUTPUT_CATEGORY_ORDER: OutputCategoryId[] = [
  "reports",
  "charts",
  "data",
  "context",
  "other",
];

const isWorkspaceContextOutput = (name?: string, path?: string) => {
  const normalizedName = String(name || "").trim();
  const normalizedPath = String(path || "").trim();
  return [normalizedName, normalizedPath].some(
    (value) =>
      DATABASE_CONTEXT_REPORT_PATTERN.test(value) ||
      DATA_PROFILE_REPORT_PATTERN.test(value)
  );
};

const OUTPUT_REPORT_EXTENSIONS = new Set([
  "md",
  "pdf",
  "doc",
  "docx",
  "ppt",
  "pptx",
  "xlsx",
]);

const OUTPUT_CHART_EXTENSIONS = new Set([
  "png",
  "jpg",
  "jpeg",
  "gif",
  "svg",
  "webp",
]);

const OUTPUT_DATA_EXTENSIONS = new Set([
  "csv",
  "tsv",
  "xls",
  "xlsx",
  "json",
  "jsonl",
  "parquet",
  "feather",
  "orc",
  "db",
  "sqlite",
]);

const OUTPUT_CATEGORY_META = {
  reports: {
    label: "报告",
    hint: "MD / PDF / Word / PPT / XLSX",
    empty: "当前还没有分析报告文件。",
    icon: FileText,
    tone: "border-amber-300/70 bg-amber-50/90 text-amber-700 shadow-[0_12px_24px_rgba(245,158,11,0.14)] dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100",
    accent: "text-amber-600 dark:text-amber-300",
  },
  charts: {
    label: "图表",
    hint: "PNG / SVG / JPG",
    empty: "当前还没有图表图像输出。",
    icon: ImageIcon,
    tone: "border-cyan-300/70 bg-cyan-50/90 text-cyan-700 shadow-[0_12px_24px_rgba(6,182,212,0.14)] dark:border-cyan-500/30 dark:bg-cyan-500/10 dark:text-cyan-100",
    accent: "text-cyan-600 dark:text-cyan-300",
  },
  data: {
    label: "数据",
    hint: "CSV / XLSX / JSON",
    empty: "当前还没有数据结果文件。",
    icon: Database,
    tone: "border-emerald-300/70 bg-emerald-50/90 text-emerald-700 shadow-[0_12px_24px_rgba(16,185,129,0.14)] dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-100",
    accent: "text-emerald-600 dark:text-emerald-300",
  },
  context: {
    label: "上下文",
    hint: "数据库上下文 / 数据知识",
    empty: "当前还没有上下文知识文档。",
    icon: FileText,
    tone: "border-indigo-300/70 bg-indigo-50/90 text-indigo-700 shadow-[0_12px_24px_rgba(99,102,241,0.14)] dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-100",
    accent: "text-indigo-600 dark:text-indigo-300",
  },
  other: {
    label: "其他",
    hint: "MD / TXT / HTML",
    empty: "当前还没有其他材料文件。",
    icon: FolderOpen,
    tone: "border-slate-300/80 bg-slate-50/95 text-slate-700 shadow-[0_12px_24px_rgba(15,23,42,0.1)] dark:border-slate-700 dark:bg-slate-900/80 dark:text-slate-100",
    accent: "text-slate-600 dark:text-slate-300",
  },
} as const;

const REPORT_TYPE_OPTIONS = [
  { value: "md", label: "Markdown" },
  { value: "pdf", label: "PDF" },
  { value: "docx", label: "Word" },
  { value: "pptx", label: "PPT" },
  { value: "xlsx", label: "Excel" },
] as const;

const DEFAULT_REPORT_TYPES = ["md", "pdf"] as const;

const REPORT_TYPE_SET = new Set<string>(REPORT_TYPE_OPTIONS.map((item) => item.value));

const normalizeWorkspaceExtension = (name?: string, extension?: string) => {
  const normalizedExtension = String(extension || "")
    .replace(/^\./, "")
    .toLowerCase();
  if (normalizedExtension) {
    return normalizedExtension;
  }
  if (!name) {
    return "txt";
  }
  const lastDot = name.lastIndexOf(".");
  return lastDot > -1 ? name.slice(lastDot + 1).toLowerCase() : "txt";
};

const getWorkspaceOutputCategory = (
  name: string,
  path: string,
  extension: string
): OutputCategoryId => {
  if (isWorkspaceContextOutput(name, path)) {
    return "context";
  }
  if (OUTPUT_REPORT_EXTENSIONS.has(extension)) {
    return "reports";
  }
  if (OUTPUT_CHART_EXTENSIONS.has(extension)) {
    return "charts";
  }
  if (OUTPUT_DATA_EXTENSIONS.has(extension)) {
    return "data";
  }
  return "other";
};

const isConvertedWorkspacePath = (path: string) => {
  const segments = String(path || "")
    .split("/")
    .filter(Boolean)
    .map((segment) => segment.toLowerCase());
  return segments.includes("converted");
};

interface AnalysisSection {
  type: "Analyze" | "Understand" | "Code" | "Execute" | "Answer";
  content: string;
  icon: string;
  color: string;
}

const DEFAULT_ANALYSIS_HISTORY_SETTINGS: AnalysisHistorySettings = {
  enabled: true,
  capture_stream_progress: true,
  capture_prompt_preview: true,
  max_runs: 120,
  stream_progress_chunk_interval: 12,
  stream_progress_char_interval: 500,
};

const createClientId = () =>
  typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;

const MODEL_PROVIDER_STORE_KEY = "modelProviderStore";
const MODEL_PROVIDER_ROLES_STORE_KEY = "modelProviderRolesStore";
const ANALYSIS_LANGUAGE_STORE_KEY = "analysisLanguage";
const LEGACY_DB_SETTINGS_STORE_KEY = "systemDbSettings";
const LEFT_PANEL_DOCKED_STORE_KEY = "leftPanelDocked";
const LEFT_PANEL_DOCKED_DEFAULT_SIZE = 7;
const LEFT_PANEL_DOCKED_MIN_SIZE = 5;
const RIGHT_PANEL_DOCKED_STORE_KEY = "rightPanelDocked";
const RIGHT_PANEL_DOCKED_DEFAULT_SIZE = 7;
const RIGHT_PANEL_DOCKED_MIN_SIZE = 5;

const getUserDbSettingsStorageKey = (username?: string | null) => {
  const normalized = String(username || "default").trim() || "default";
  return `systemDbSettings:${normalized}`;
};

const getUserDataSourceSelectionStorageKey = (username?: string | null) => {
  const normalized = String(username || "default").trim() || "default";
  return `dataSourceSelection:${normalized}`;
};

const createEmptyModelProviderRoleState = (): ModelProviderRoleState => ({
  providers: [],
  selectedId: "",
});

const createEmptyModelProviderRoles = (): ModelProviderRoles => ({
  analysis: createEmptyModelProviderRoleState(),
  vector: createEmptyModelProviderRoleState(),
  parsing: createEmptyModelProviderRoleState(),
});

const normalizeModelProviderRoles = (
  raw: unknown,
  startupMode: StartupMode = STARTUP_MODE,
  legacyProviders?: Array<Partial<ModelProviderConfig>>,
  legacySelectedId?: string
): ModelProviderRoles => {
  const source = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const incomingRoles =
    source.roles && typeof source.roles === "object"
      ? (source.roles as Record<string, unknown>)
      : {};
  const normalized = createEmptyModelProviderRoles();

  MODEL_CONFIG_ROLE_OPTIONS.forEach(({ id }) => {
    const roleSource =
      incomingRoles[id] && typeof incomingRoles[id] === "object"
        ? (incomingRoles[id] as Record<string, unknown>)
        : {};
    const fallbackProviders =
      id === "analysis"
        ? Array.isArray(source.providers)
          ? (source.providers as Array<Partial<ModelProviderConfig>>)
          : Array.isArray(legacyProviders)
            ? legacyProviders
            : []
        : [];
    const providersInput = Array.isArray(roleSource.providers)
      ? (roleSource.providers as Array<Partial<ModelProviderConfig>>)
      : fallbackProviders;
    const library = buildModelProviderLibrary(providersInput, startupMode);
    const selectedId =
      typeof roleSource.selectedId === "string"
        ? roleSource.selectedId
        : typeof roleSource.selected_id === "string"
          ? roleSource.selected_id
          : id === "analysis"
            ? typeof source.selectedId === "string"
              ? source.selectedId
              : typeof source.selected_id === "string"
                ? source.selected_id
                : legacySelectedId || ""
            : "";
    const ordered = orderModelProviders(library);
    normalized[id] = {
      providers: ordered,
      selectedId: library[selectedId] ? selectedId : ordered[0]?.id || "",
      config:
        roleSource.config && typeof roleSource.config === "object"
          ? sanitizeModelProviderForStartupMode(roleSource.config as ModelProviderConfig, startupMode)
          : undefined,
    };
  });

  return normalized;
};

const resolveModelRoleState = (
  roleState?: Partial<ModelProviderRoleState> | null,
  startupMode: StartupMode = STARTUP_MODE
) => {
  const providers = Array.isArray(roleState?.providers) ? roleState?.providers : [];
  const library = buildModelProviderLibrary(providers, startupMode);
  const ordered = orderModelProviders(library);
  const selectedId = roleState?.selectedId;
  // 优先级：显式保存的当前配置 → selectedId 对应条目 → 列表首项 → 默认预设
  const config =
    (roleState?.config
      ? sanitizeModelProviderForStartupMode(roleState.config, startupMode)
      : null) ||
    (selectedId ? library[selectedId] : undefined) ||
    ordered[0] ||
    sanitizeModelProviderForStartupMode(undefined, startupMode);
  return {
    config,
    library,
    ordered,
    headersInput: stringifyModelHeaders(config.headers),
  };
};

const sanitizeDbSourceToken = (value: unknown) =>
  String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

const buildDatabaseConnectionId = (
  dbType: string,
  config: Record<string, unknown>
) => {
  const normalizedType = normalizeDbTypeForRequest(dbType);
  const dbName = sanitizeDbSourceToken(config.database);
  if (normalizedType === "sqlite") {
    return `db_${normalizedType}_${dbName || "local"}`;
  }
  const host = sanitizeDbSourceToken(config.host);
  const port = sanitizeDbSourceToken(config.port);
  const user = sanitizeDbSourceToken(config.user);
  return `db_${normalizedType}_${host || "localhost"}_${port || "default"}_${user || "user"}_${dbName || "database"}`;
};

const normalizeSavedDbConnections = (connections: unknown): SavedDatabaseConnection[] => {
  if (!Array.isArray(connections)) {
    return [];
  }

  const normalized: SavedDatabaseConnection[] = [];
  const seenIds = new Set<string>();

  connections.forEach((raw, index) => {
    if (!raw || typeof raw !== "object") {
      return;
    }

    const source = raw as Record<string, unknown>;
    const dbType = normalizeDbTypeForRequest(String(source.dbType || source.db_type || "mysql"));
    const sourceConfig =
      source.config && typeof source.config === "object"
        ? (source.config as Record<string, unknown>)
        : {};

    const normalizedConfig = {
      host: String(sourceConfig.host || "").trim(),
      port: String(sourceConfig.port || "").trim(),
      user: String(sourceConfig.user || "").trim(),
      password: String(sourceConfig.password || ""),
      database: String(sourceConfig.database || "").trim(),
      properties: String(sourceConfig.properties || sourceConfig.jdbc_properties || "").trim(),
      region: String(sourceConfig.region || sourceConfig.region_id || "").trim(),
      use_env_credentials: Boolean(sourceConfig.use_env_credentials),
      tunnel_endpoint: String(sourceConfig.tunnel_endpoint || "").trim(),
      logview_host: String(sourceConfig.logview_host || "").trim(),
      quota_name: String(sourceConfig.quota_name || "").trim(),
      endpoint_mode: String(sourceConfig.endpoint_mode || "").trim(),
      schema: String(sourceConfig.schema || "").trim(),
    };

    if (!normalizedConfig.database) {
      return;
    }

    const fallbackId = buildDatabaseConnectionId(dbType, normalizedConfig as Record<string, unknown>);
    const incomingId = String(source.id || "").trim();
    const candidateId = incomingId || fallbackId || `db_source_${index + 1}`;
    const uniqueId = seenIds.has(candidateId) ? `${candidateId}_${index + 1}` : candidateId;
    seenIds.add(uniqueId);

    const defaultLabel =
      dbType === "sqlite"
        ? `${dbType}@${normalizedConfig.database}`
        : `${dbType}@${normalizedConfig.user || "anonymous"}@${normalizedConfig.host || "localhost"}:${normalizedConfig.port || "default"}/${normalizedConfig.database}`;

    normalized.push({
      id: uniqueId,
      dbType,
      label: String(source.label || "").trim() || defaultLabel,
      config: normalizedConfig,
    });
  });

  return normalized;
};

const areSameStringArrays = (left: string[], right: string[]) => {
  if (left.length !== right.length) {
    return false;
  }
  return left.every((item, index) => item === right[index]);
};

type AnalysisLanguage = "zh-CN" | "en";

const normalizeAnalysisLanguage = (value?: string | null): AnalysisLanguage => {
  const normalized = String(value || "").trim().toLowerCase().replace("_", "-");
  if (normalized === "en" || normalized === "en-us" || normalized === "en-gb" || normalized === "english") {
    return "en";
  }
  return "zh-CN";
};

const ANALYSIS_LANGUAGE_OPTIONS: Array<{
  value: AnalysisLanguage;
  label: string;
  description: string;
}> = [
  {
    value: "zh-CN",
    label: "中文（简体）",
    description: "用于分析思考、交互提示与报告输出",
  },
  {
    value: "en",
    label: "English",
    description: "Use English for analysis reasoning, interactive prompts, and report output",
  },
];

const getAnalysisLanguageLabel = (value: AnalysisLanguage) => {
  return value === "en" ? "English" : "中文（简体）";
};

const getPresetByProviderId = (id?: string) => {
  if (!id) return undefined;
  return MODEL_PROVIDER_PRESETS.find((item) => item.id === id);
};

const getPresetByProviderType = (providerType?: string) => {
  if (!providerType) return undefined;
  return MODEL_PROVIDER_PRESETS.find((item) => item.providerType === providerType);
};

const getFirstRemoteModelPreset = () =>
  MODEL_PROVIDER_PRESETS.find((item) => !item.isLocal) || MODEL_PROVIDER_PRESETS[0];

const isLocalModelProvider = (config?: Partial<ModelProviderConfig> | null) => {
  const baseUrl = String(config?.baseUrl || "").trim();
  return Boolean(config?.isLocal) || isLikelyLocalModelBaseUrl(baseUrl);
};

const normalizeModelProviderEntry = (
  input?: Partial<ModelProviderConfig> | null
): ModelProviderConfig => {
  const source = input && typeof input === "object" ? input : {};
  const preset =
    getPresetByProviderId(source.id) ||
    getPresetByProviderType(source.providerType) ||
    MODEL_PROVIDER_PRESETS[0];

  const rawHeaders =
    source.headers && typeof source.headers === "object"
      ? (source.headers as Record<string, string>)
      : {};
  const resolvedBaseUrl = String(source.baseUrl ?? preset.baseUrl ?? "");
  const resolvedIsLocal =
    typeof source.isLocal === "boolean"
      ? source.isLocal || isLikelyLocalModelBaseUrl(resolvedBaseUrl)
      : Boolean(preset.isLocal) || isLikelyLocalModelBaseUrl(resolvedBaseUrl);

  return cloneModelProviderConfig({
    ...preset,
    ...source,
    id: source.id || preset.id,
    baseUrl: resolvedBaseUrl,
    isLocal: resolvedIsLocal,
    headers: {
      ...(preset.headers || {}),
      ...rawHeaders,
    },
  });
};

const sanitizeModelProviderForStartupMode = (
  input?: Partial<ModelProviderConfig> | null,
  startupMode: StartupMode = STARTUP_MODE
) => {
  const normalized = normalizeModelProviderEntry(input);
  if (startupMode !== "cpu_only" || !isLocalModelProvider(normalized)) {
    return normalized;
  }
  return cloneModelProviderConfig(getFirstRemoteModelPreset());
};

const buildModelProviderLibrary = (
  providers: Array<Partial<ModelProviderConfig>>,
  startupMode: StartupMode = STARTUP_MODE
): Record<string, ModelProviderConfig> => {
  const library: Record<string, ModelProviderConfig> = {};
  providers.forEach((item) => {
    if (!item || typeof item !== "object") return;
    const normalized = sanitizeModelProviderForStartupMode(item, startupMode);
    if (!normalized.id) return;
    library[normalized.id] = normalized;
  });
  return library;
};

/**
 * 已保存模型列表的展示顺序：始终为插入顺序（稳定）。
 * 刻意不再把选中项重排到头部，避免用户记忆错位。
 */
const orderModelProviders = (
  library: Record<string, ModelProviderConfig>
): ModelProviderConfig[] => Object.values(library);

const normalizeComparableUrl = (value?: string | null) =>
  String(value || "")
    .trim()
    .replace(/\/+$/, "")
    .toLowerCase();

type CodeBlockViewProps = {
  language: string;
  code: string;
  showHeader?: boolean;
  isDarkMode: boolean;
  onEdit: (code: string) => void;
};

const CodeBlockView = memo(function CodeBlockView({
  language,
  code,
  showHeader = false,
  isDarkMode,
  onEdit,
}: CodeBlockViewProps) {
  const { toast } = useToast();
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [isCopied, setIsCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code.trim());
      setIsCopied(true);
      setTimeout(() => setIsCopied(false), 1500);
      toast({ description: "已复制代码" });
    } catch {
      toast({ description: "复制失败", variant: "destructive" });
    }
  };

  const isLargeCode = code.length > 8000;

  return (
    <div className="code-block my-3 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden">
      {showHeader && (
        <div className="flex items-center justify-between bg-gray-50 dark:bg-gray-800 px-3 py-2 text-xs">
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setIsCollapsed(!isCollapsed)}
              className="h-5 w-5 p-0 text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
            >
              {isCollapsed ? (
                <ChevronRight className="h-3 w-3" />
              ) : (
                <ChevronDown className="h-3 w-3" />
              )}
            </Button>
            <span className="text-gray-600 dark:text-gray-300">Code</span>
            <span className="text-gray-500 font-mono">{language || "text"}</span>
            {isLargeCode && (
              <span className="text-[10px] text-gray-400">
                （代码较长，已关闭高亮）
              </span>
            )}
          </div>
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="sm"
              onClick={handleCopy}
              className="h-5 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
            >
              {isCopied ? (
                <Check className="h-3 w-3" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => onEdit(code.trim())}
              className="h-5 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
            >
              <Edit className="h-3 w-3" />
            </Button>
          </div>
        </div>
      )}
      {!showHeader || !isCollapsed ? (
        isLargeCode ? (
          <pre className="m-0 p-3 text-xs overflow-x-auto whitespace-pre-wrap font-mono bg-transparent">
            {code.trim()}
          </pre>
        ) : (
          <SyntaxHighlighter
            language={language || "text"}
            style={isDarkMode ? oneDark : oneLight}
            customStyle={{
              margin: 0,
              background: "transparent",
              overflowX: "hidden",
              whiteSpace: "pre-wrap",
            }}
            codeTagProps={{
              style: {
                fontFamily: "var(--font-mono)",
                fontSize: "0.875rem",
                whiteSpace: "pre-wrap",
              },
            }}
          >
            {code.trim()}
          </SyntaxHighlighter>
        )
      ) : null}
    </div>
  );
});

type ChatMessageItemProps = {
  message: Message;
  messageIndex: number;
  isStreaming: boolean;
  renderAssistant: (content: string, messageIndex?: number) => React.ReactNode;
  renderAssistantStreaming: (content: string, messageIndex?: number) => React.ReactNode;
};

const ChatMessageItem = memo(
  function ChatMessageItem({
    message,
    messageIndex,
    isStreaming,
    renderAssistant,
    renderAssistantStreaming,
  }: ChatMessageItemProps) {
    return (
      <div className="space-y-2">
        {message.sender === "user" ? (
          <div className="flex items-start justify-end gap-2">
            <div className="max-w-[80%] bg-black text-white dark:bg-white dark:text-black rounded-lg px-4 py-3 message-bubble message-appear">
              <div className="text-sm break-words whitespace-pre-wrap">
                {message.content}
              </div>
            </div>
            <Avatar>
              <AvatarFallback className="text-[10px]">U</AvatarFallback>
            </Avatar>
          </div>
        ) : (
          <div className="flex items-start gap-2 min-w-0">
            <Avatar>
              <AvatarFallback className="text-[10px]">
                <Sparkles className="h-3 w-3" />
              </AvatarFallback>
            </Avatar>
            <div className="min-w-0 flex-1 message-appear">
              <div className="text-sm font-medium text-gray-600 dark:text-gray-400 mb-2">
                观雨
              </div>
              <div className="space-y-4 min-w-0">
                {message.conversationMode === "chat" ? (
                  <div className="markdown-content break-words"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown></div>
                ) : isStreaming ? (
                  renderAssistantStreaming(message.content, messageIndex)
                ) : (
                  renderAssistant(message.content, messageIndex)
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    );
  },
  (prev, next) => {
    return (
      prev.message === next.message &&
      prev.messageIndex === next.messageIndex &&
      prev.isStreaming === next.isStreaming &&
      prev.renderAssistant === next.renderAssistant &&
      prev.renderAssistantStreaming === next.renderAssistantStreaming
    );
  }
);

type StructuredSectionType =
  | "Analyze"
  | "Understand"
  | "Code"
  | "Execute"
  | "Answer"
  | "File"
  | "TaskTree"
  | "DataDictionary";

type StepSectionConfig = {
  icon: string;
  color: string;
};

type DisplayStepSection = {
  sectionKey: string;
  label: string;
  config: StepSectionConfig;
  isComplete: boolean;
  source: "message" | "runtime";
  targetSectionKey?: string;
};

type RuntimeProgressMilestone = {
  sectionKey: string;
  stage: string;
  label: string;
  summary: string;
  status: string;
  config: StepSectionConfig;
  isComplete: boolean;
};

const RUNTIME_EVENT_NOISE_MARKERS = [
  "stream_progress",
  "chunk",
  "token",
  "heartbeat",
  "prompt_preview",
  "prompt_snapshot",
];

const RUNTIME_STAGE_CONFIG: Record<string, { label: string; config: StepSectionConfig }> = {
  session: { label: "会话启动", config: { icon: "◎", color: "bg-slate-500" } },
  round: { label: "轮次推进", config: { icon: "↻", color: "bg-slate-500" } },
  prompt: { label: "提示装配", config: { icon: "✳", color: "bg-indigo-500" } },
  planner: { label: "任务规划", config: { icon: "◫", color: "bg-cyan-500" } },
  guidance: { label: "过程指导", config: { icon: "☰", color: "bg-cyan-500" } },
  knowledge: { label: "知识注入", config: { icon: "⚑", color: "bg-cyan-500" } },
  database: { label: "数据库处理", config: { icon: "▣", color: "bg-blue-500" } },
  sql: { label: "SQL取数", config: { icon: "◪", color: "bg-blue-500" } },
  llm: { label: "模型推理", config: { icon: "🧠", color: "bg-cyan-500" } },
  code: { label: "代码执行", config: { icon: "💻", color: "bg-gray-500" } },
  r: { label: "R分析", config: { icon: "◬", color: "bg-orange-500" } },
  artifact: { label: "产物整理", config: { icon: "⬚", color: "bg-violet-500" } },
  report: { label: "报告整理", config: { icon: "▤", color: "bg-violet-500" } },
  recovery: { label: "恢复兜底", config: { icon: "↺", color: "bg-amber-500" } },
  export: { label: "结果导出", config: { icon: "⇪", color: "bg-violet-500" } },
  answer: { label: "结论输出", config: { icon: "✅", color: "bg-blue-900" } },
};

type MarketplaceExecutionSummary = {
  invocationType: "tool" | "skill" | "unknown";
  itemId: string;
  action: string;
  runId: string;
  status: string;
  runtime: string;
  outputs: string[];
  artifacts: string[];
  detailContent: string;
};

const parseMarketplacePairs = (input: string): Record<string, string> => {
  const pairs: Record<string, string> = {};
  const pairRe = /([a-zA-Z_][\w-]*)=("[^"]*"|'[^']*'|[^\s]+)/g;
  let match: RegExpExecArray | null;

  while ((match = pairRe.exec(input)) !== null) {
    const [, key, rawValue] = match;
    pairs[key] = rawValue.replace(/^['"]|['"]$/g, "");
  }

  return pairs;
};

const parseMarketplaceExecutionSummary = (content: string): MarketplaceExecutionSummary | null => {
  if (!content.includes("[Marketplace ")) {
    return null;
  }

  let invocationType: MarketplaceExecutionSummary["invocationType"] = "unknown";
  let itemId = "";
  let action = "";
  let runId = "";
  let status = "";
  let runtime = "";
  const outputs: string[] = [];
  const artifacts: string[] = [];
  const detailLines: string[] = [];
  let hasMarketplaceLine = false;

  for (const line of content.split(/\r?\n/)) {
    const trimmedLine = line.trimEnd();
    const markerMatch = trimmedLine.match(/^\[Marketplace (OK|Run|Output|Artifact)\]\s*(.*)$/);
    if (!markerMatch) {
      detailLines.push(line);
      continue;
    }

    hasMarketplaceLine = true;
    const [, markerType, payloadRaw] = markerMatch;
    const payload = payloadRaw.trim();

    if (markerType === "OK") {
      const pairs = parseMarketplacePairs(payload);
      const kind = String(pairs.kind || "").trim().toLowerCase();
      if (kind === "skill") {
        invocationType = "skill";
      } else if (pairs.tool) {
        invocationType = "tool";
      }
      itemId = String(pairs.tool || pairs.id || itemId || "").trim();
      action = String(pairs.action || action || "").trim();
    } else if (markerType === "Run") {
      const pairs = parseMarketplacePairs(payload);
      runId = String(pairs.run_id || runId || "").trim();
      status = String(pairs.status || status || "").trim();
      runtime = String(pairs.runtime || runtime || "").trim();
    } else if (markerType === "Output") {
      if (payload) {
        outputs.push(payload);
      }
    } else if (markerType === "Artifact") {
      artifacts.push(
        ...payload
          .split(",")
          .map((entry) => entry.trim())
          .filter(Boolean)
      );
    }
  }

  if (!hasMarketplaceLine) {
    return null;
  }

  return {
    invocationType,
    itemId,
    action,
    runId,
    status,
    runtime,
    outputs: Array.from(new Set(outputs)),
    artifacts: Array.from(new Set(artifacts)),
    detailContent: detailLines.join("\n").trim(),
  };
};

function MarketplaceExecutionCard({ summary }: { summary: MarketplaceExecutionSummary }) {
  const label = summary.invocationType === "skill" ? "技能" : "工具";

  return (
    <div className="rounded-lg border border-orange-200 bg-orange-50/80 p-3 text-xs text-orange-900 dark:border-orange-800 dark:bg-orange-950/20 dark:text-orange-100">
      <div className="flex items-center gap-2 text-sm font-medium">
        <Bot className="h-4 w-4" />
        工具/技能调用记录
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        {summary.itemId ? (
          <span className="rounded-full border border-orange-200 bg-white/80 px-2 py-1 dark:border-orange-700 dark:bg-orange-950/40">
            {label}：{summary.itemId}
          </span>
        ) : null}
        {summary.action ? (
          <span className="rounded-full border border-orange-200 bg-white/80 px-2 py-1 dark:border-orange-700 dark:bg-orange-950/40">
            动作：{summary.action}
          </span>
        ) : null}
        {summary.runId ? (
          <span className="rounded-full border border-orange-200 bg-white/80 px-2 py-1 dark:border-orange-700 dark:bg-orange-950/40">
            Run：{summary.runId}
          </span>
        ) : null}
        {summary.status ? (
          <span className="rounded-full border border-orange-200 bg-white/80 px-2 py-1 dark:border-orange-700 dark:bg-orange-950/40">
            状态：{summary.status}
          </span>
        ) : null}
        {summary.runtime ? (
          <span className="rounded-full border border-orange-200 bg-white/80 px-2 py-1 dark:border-orange-700 dark:bg-orange-950/40">
            执行器：{summary.runtime}
          </span>
        ) : null}
      </div>
      {summary.outputs.length ? (
        <div className="mt-2 flex items-start gap-2 text-orange-800 dark:text-orange-200">
          <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>输出：{summary.outputs.join("、")}</span>
        </div>
      ) : null}
      {summary.artifacts.length ? (
        <div className="mt-1 flex items-start gap-2 text-orange-800 dark:text-orange-200">
          <FolderOpen className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>产物：{summary.artifacts.join("、")}</span>
        </div>
      ) : null}
    </div>
  );
}

const StreamingMarkdownBlock = memo(
  function StreamingMarkdownBlock({
    content,
    renderMarkdownContent,
    className,
  }: {
    content: string;
    renderMarkdownContent: (content: string) => React.ReactNode;
    className?: string;
  }) {
    if (!content.trim()) return null;
    return <div className={className}>{renderMarkdownContent(content)}</div>;
  },
  (prev, next) =>
    prev.content === next.content &&
    prev.renderMarkdownContent === next.renderMarkdownContent &&
    prev.className === next.className
);

const StreamingSectionBody = memo(
  function StreamingSectionBody({
    type,
    content,
    isComplete,
    renderSectionContent,
    renderExecuteContent,
  }: {
    type: StructuredSectionType;
    content: string;
    isComplete: boolean;
    renderSectionContent: (content: string) => React.ReactNode;
    renderExecuteContent: (content: string, isComplete: boolean) => React.ReactNode;
  }) {
    if (!content.trim()) return null;
    if (!isComplete) {
      if (type === "TaskTree") {
        return (
          <div className="p-3 text-sm text-amber-600 dark:text-amber-400 animate-pulse">
            正在生成分析任务树...
          </div>
        );
      }
      if (type === "DataDictionary") {
        return (
          <div className="p-3 text-sm text-amber-600 dark:text-amber-400 animate-pulse">
            正在生成 AI 数据字典理解...
          </div>
        );
      }
      if (type === "Execute") {
        return <>{renderExecuteContent(content, false)}</>;
      }
      if (type === "Code") {
        return (
          <pre className="m-0 text-xs overflow-x-auto whitespace-pre-wrap font-mono">
            {content}
          </pre>
        );
      }
      return (
        <div className="text-sm break-words whitespace-pre-wrap">{content}</div>
      );
    }
    // Completed TaskTree: show structured summary instead of raw JSON
    if (type === "TaskTree") {
      const parsed = parseTaskTreeContent(content);
      if (parsed) {
        const tasks = parsed.tasks;
        const countAll = (nodes: TaskTreeNode[]): number =>
          nodes.reduce((s, n) => s + 1 + (n.children ? countAll(n.children) : 0), 0);
        return (
          <div className="text-sm text-amber-700 dark:text-amber-300">
            <div className="mb-2 font-medium">
              已生成 {tasks.length} 个主任务，共 {countAll(tasks)} 个分析步骤
            </div>
            <div className="space-y-1">
              {tasks.map((t: TaskTreeNode) => (
                <div key={t.id} className="flex items-start gap-2">
                  <span className="text-amber-500 font-mono shrink-0">[{t.id}]</span>
                  <span>{t.name}</span>
                  {t.description && (
                    <span className="text-gray-400 text-xs ml-1">— {t.description}</span>
                  )}
                  {t.children && (
                    <span className="text-xs text-gray-400">(+{t.children.length} 子任务)</span>
                  )}
                </div>
              ))}
            </div>
            <div className="mt-3 text-xs text-gray-500">
              任务选择面板已自动弹出，请勾选要执行的分析步骤
            </div>
          </div>
        );
      }
      return <div className="text-sm text-gray-500">任务树数据格式异常，请重新生成</div>;
    }
    if (type === "DataDictionary") {
      const parsed = parseDataDictionaryContent(content);
      const itemCount = parsed?.items.length || 0;
      return (
        <div className="text-sm text-amber-700 dark:text-amber-300">
          <div className="mb-2 font-medium">
            {itemCount > 0 ? `AI 已记录 ${itemCount} 条数据字典理解` : "AI 已记录数据字典理解"}
          </div>
          <div className="text-xs text-gray-500">
            分析过程中不再弹出确认对话框。请在设置 → 数据字典中查看、修改并保存 AI 关联理解的数据定义。
          </div>
        </div>
      );
    }
    if (type === "Execute") {
      return <>{renderExecuteContent(content, true)}</>;
    }
    return <div className="markdown-content">{renderSectionContent(content)}</div>;
  },
  (prev, next) =>
    prev.type === next.type &&
    prev.content === next.content &&
    prev.isComplete === next.isComplete &&
    prev.renderSectionContent === next.renderSectionContent &&
    prev.renderExecuteContent === next.renderExecuteContent
);

// 智能体行为原则配置
const ANALYSIS_PRINCIPLES = [
  { label: "自我纠错", desc: "自动检测错误并尝试修复，最多重试3次", key: "selfCorrectionEnabled" },
  { label: "短代码预测试", desc: "执行复杂分析前，先用小样本验证关键假设", key: "shortTestEnabled" },
  { label: "大任务拆分", desc: "将复杂目标分解为结构化任务树逐步执行", key: "taskDecompositionEnabled" },
  { label: "可解释性输出", desc: "输出特征重要性、判断依据链条等解释信息", key: "explainabilityEnabled" },
  { label: "高效处理", desc: "复用中间结果，避免重复代码，并行执行", key: "efficientProcessingEnabled" },
  { label: "死循环检测", desc: "自动检测并跳出分析死循环，更换分析策略", key: "deadLoopDetectionEnabled" },
] as const;

const resolveDefaultModelVersion = (startupMode: StartupMode): "mlx" | "gpu" | "cpu" => {
  if (startupMode === "cpu_only") {
    return "cpu";
  }
  if (typeof navigator !== "undefined") {
    const fingerprint = `${navigator.platform || ""} ${navigator.userAgent || ""}`.toLowerCase();
    if (/(mac|iphone|ipad)/.test(fingerprint)) {
      return "mlx";
    }
  }
  return "gpu";
};

const normalizeModelVersionValue = (value: unknown, startupMode: StartupMode): "mlx" | "gpu" | "cpu" => {
  const normalized = String(value || "").trim().toLowerCase();
  if (normalized === "mlx" || normalized === "gpu" || normalized === "cpu") {
    return normalized;
  }
  return resolveDefaultModelVersion(startupMode);
};

const isLoopbackHandoffOrigin = (hostname: string) => ["localhost", "127.0.0.1", "::1", "[::1]"].includes(hostname.toLowerCase());

export function ThreePanelInterface() {
  const startupMode = STARTUP_MODE;
  const isCpuOnlyStartupMode = startupMode === "cpu_only";
  const { toast } = useToast();
  const [isDarkMode, setIsDarkMode] = useState(false); // 服务端默认 false
  const [mounted, setMounted] = useState(false);
  const [editorHeight, setEditorHeight] = useState(60); // 编辑器高度百分比
  const [collapsedSections, setCollapsedSections] = useState<
    Record<string, boolean>
  >({});
  const [autoCollapseEnabled, setAutoCollapseEnabled] = useState(true);
  const [manualLocks, setManualLocks] = useState<Record<string, boolean>>({});
  const [showAccountDetailsDialog, setShowAccountDetailsDialog] = useState(false);
  const [showAboutDialog, setShowAboutDialog] = useState(false);
  const [showChangePasswordDialog, setShowChangePasswordDialog] = useState(false);
  const [currentPasswordInput, setCurrentPasswordInput] = useState("");
  const [newPasswordInput, setNewPasswordInput] = useState("");
  const [confirmPasswordInput, setConfirmPasswordInput] = useState("");
  const [isChangingPassword, setIsChangingPassword] = useState(false);

  // Session ID：用于区分不同浏览器用户（无需登录）
  const [sessionId, setSessionId] = useState<string>("");
  const CHAT_STORAGE_KEY = "chat_messages_v1";

  const {
    currentUser, setCurrentUser, isLoggedIn, setIsLoggedIn,
    showAuthModal, setShowAuthModal,
    isLoginMode, setIsLoginMode,
    authUsername, setAuthUsername,
    authPassword, setAuthPassword,
    registeredUsers,
    showLogoutConfirm, setShowLogoutConfirm,
    handleAuth, handleLogout, performLogout: performLogoutRaw,
    loginAsHaiSeeHandoffUser,
    loadRegisteredUsers,
    userRef,
  } = useAuth({
    onWorkspaceRefresh: async () => {
      // Workspace refresh is handled by the polling useEffect
    },
    clearMessages: () => {
      setMessages([createWelcomeMessage("welcome-1")]);
    },
    setSessionId,
  });

  // 步骤导航相关状态
  const [activeSection, setActiveSection] = useState<string>("");
  const manualStepNavigationRef = useRef(false);
  const stepNavigatorRef = useRef<HTMLDivElement>(null);
  const activeStepRefs = useRef<Map<string, HTMLDivElement>>(new Map());

  const [messages, setMessages] = useState<Message[]>([
    createWelcomeMessage("welcome-1"),
  ]);
  const composerMinHeight = 120;
  const composerDefaultHeight = 144;
  const composerMaxHeightRatio = 0.7;
  const [inputValue, setInputValue] = useState("");
  const [composerHeight, setComposerHeight] = useState(composerDefaultHeight);
  const [composerHeightMode, setComposerHeightMode] = useState<"auto" | "manual">("auto");
  const [isComposerCollapsed, setIsComposerCollapsed] = useState(false);
  const [historyInputs, setHistoryInputs] = useState<string[]>([]);
  const [isTyping, setIsTyping] = useState(false);
  const [isLeftPanelDocked, setIsLeftPanelDocked] = useState(false);
  const [isRightPanelDocked, setIsRightPanelDocked] = useState(false);
  const [showModelConfigAlert, setShowModelConfigAlert] = useState(false);
  // 抑制轮询刷新的计数器（>0 时轮询不更新状态）
  const {
    attachments, setAttachments,
    workspaceFiles, setWorkspaceFiles,
    workspaceTree, setWorkspaceTree,
    isUploading, setIsUploading,
    treeContainerRef,
    suppressRefreshCount: suppressWorkspaceRefreshCount,
    suppressDuringFileRestore,
    loadFiles: loadWorkspaceFiles,
    loadTree: loadWorkspaceTree,
    refresh: refreshWorkspace,
    deleteFile,
    deleteDir,
  } = useWorkspace({ sessionId, userRef });
  const userWorkspace = useUserWorkspace({ accountId: currentUser || "", sessionId });
  const [showUserWorkspace, setShowUserWorkspace] = useState(false);
  const importControllerRef = useRef<AbortController | null>(null);
  useEffect(() => () => { importControllerRef.current?.abort(); }, [currentUser, sessionId]);

  const [selectedCodeSection, setSelectedCodeSection] = useState<string>("");
  const [codeEditorContent, setCodeEditorContent] = useState("");
  const [showCodeEditor, setShowCodeEditor] = useState(false);
  const [isExecutingCode, setIsExecutingCode] = useState(false);
  const [codeExecutionResult, setCodeExecutionResult] = useState("");
  const [analysisStrategy, setAnalysisStrategy] = useState<string>("聚焦诉求");
  const [temperature, setTemperature] = useState<number | null>(null); // null means auto based on strategy
  const [analysisMode, setAnalysisMode] = useState<string>("full_agent"); // "interactive" or "full_agent"
  const [conversationMode, setConversationMode] = useState<"analysis" | "chat">("analysis");
  useEffect(() => { setConversationMode("analysis"); }, [currentUser, isLoggedIn]);
  const [modelVersion, setModelVersion] = useState<"mlx" | "gpu" | "cpu">(STARTUP_MODE === "cpu_only" ? "cpu" : "mlx");
  const [showSettingsDialog, setShowSettingsDialog] = useState(false); // 系统设置弹窗
  // 七大原则开关
  const [selfCorrectionEnabled, setSelfCorrectionEnabled] = useState(true);
  const [shortTestEnabled, setShortTestEnabled] = useState(true);
  const [taskDecompositionEnabled, setTaskDecompositionEnabled] = useState(true);
  const [explainabilityEnabled, setExplainabilityEnabled] = useState(true);
  const [efficientProcessingEnabled, setEfficientProcessingEnabled] = useState(true);
  const [deadLoopDetectionEnabled, setDeadLoopDetectionEnabled] = useState(true);

  // 过程指导 (Side Guidance) 历史
  const [sideGuidanceHistory, setSideGuidanceHistory] = useState<string[]>([]);
  const [sideGuidanceIndex, setSideGuidanceIndex] = useState(-1);

  // 数据库连接相关状态
  const [showSystemSettings, setShowSystemSettings] = useState(false);
  const [showCaseFindingWorkbench, setShowCaseFindingWorkbench] = useState(false);
  const [showDatabaseRelationshipDialog, setShowDatabaseRelationshipDialog] = useState(false);
  const [systemSettingsTab, setSystemSettingsTab] = useState<SystemSettingsTab>("model");
  const [modelProviderConfig, setModelProviderConfig] = useState<ModelProviderConfig>(
    cloneModelProviderConfig()
  );
  const [modelProviderLibrary, setModelProviderLibrary] = useState<Record<string, ModelProviderConfig>>({});
  const [vectorModelProviderConfig, setVectorModelProviderConfig] = useState<ModelProviderConfig>(
    cloneModelProviderConfig()
  );
  const [vectorModelProviderLibrary, setVectorModelProviderLibrary] = useState<Record<string, ModelProviderConfig>>({});
  const [parsingModelProviderConfig, setParsingModelProviderConfig] = useState<ModelProviderConfig>(
    cloneModelProviderConfig()
  );
  const [parsingModelProviderLibrary, setParsingModelProviderLibrary] = useState<Record<string, ModelProviderConfig>>({});
  const [serverDefaultProviderState, setServerDefaultProviderState] = useState<{
    baseUrl: string;
    hasApiKey: boolean;
  }>({
    baseUrl: API_CONFIG.AI_API_BASE_URL,
    hasApiKey: false,
  });
  const [modelHeadersInput, setModelHeadersInput] = useState("");
  const [showRawModelHeaders, setShowRawModelHeaders] = useState(false);
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [isFetchingModelList, setIsFetchingModelList] = useState(false);
  const [isTestingModelConnection, setIsTestingModelConnection] = useState(false);
  const [modelTestStatus, setModelTestStatus] = useState<{
    status: string;
    message: string;
    testedAt: string | null;
    latencyMs?: number | null;
    responseExcerpt?: string;
  }>({
    status: "never_tested",
    message: "尚未获取模型列表",
    testedAt: null,
    latencyMs: null,
    responseExcerpt: "",
  });
  const [vectorModelHeadersInput, setVectorModelHeadersInput] = useState("");
  const [showRawVectorModelHeaders, setShowRawVectorModelHeaders] = useState(false);
  const [vectorAvailableModels, setVectorAvailableModels] = useState<string[]>([]);
  const [isFetchingVectorModelList, setIsFetchingVectorModelList] = useState(false);
  const [isTestingVectorModelConnection, setIsTestingVectorModelConnection] = useState(false);
  const [vectorModelTestStatus, setVectorModelTestStatus] = useState<{
    status: string;
    message: string;
    testedAt: string | null;
    latencyMs?: number | null;
    responseExcerpt?: string;
  }>({
    status: "never_tested",
    message: "尚未获取模型列表",
    testedAt: null,
    latencyMs: null,
    responseExcerpt: "",
  });
  const [parsingModelHeadersInput, setParsingModelHeadersInput] = useState("");
  const [showRawParsingModelHeaders, setShowRawParsingModelHeaders] = useState(false);
  const [parsingAvailableModels, setParsingAvailableModels] = useState<string[]>([]);
  const [isFetchingParsingModelList, setIsFetchingParsingModelList] = useState(false);
  const [isTestingParsingModelConnection, setIsTestingParsingModelConnection] = useState(false);
  const [parsingModelTestStatus, setParsingModelTestStatus] = useState<{
    status: string;
    message: string;
    testedAt: string | null;
    latencyMs?: number | null;
    responseExcerpt?: string;
  }>({
    status: "never_tested",
    message: "尚未获取模型列表",
    testedAt: null,
    latencyMs: null,
    responseExcerpt: "",
  });
  const {
    showDialog: showDatabaseDialog,
    setShowDialog: setShowDatabaseDialog,
    dbType, setDbType: handleDbTypeChange,
    dbConfig, setDbConfig,
    dbPrompt, setDbPrompt,
    dbGeneratedSql, setDbGeneratedSql,
    dbDatasetName, setDbDatasetName,
    dbExecuteMode, setDbExecuteMode,
    dbExportFormat, setDbExportFormat,
    dbPreviewColumns,
    dbPreviewRows,
    dbPreviewRowCount,
    dbPreviewTruncated,
    dbPreviewMaxRows,
    isTestingDb, isGeneratingSql, isExecutingDbSql, isDbTested,
    isPreviewingDbSql,
    availableDatabaseNames,
    isLoadingDatabaseNames,
    databaseListError,
    maxComputeTables,
    maxComputeTableTotal,
    maxComputeTableMatched,
    maxComputeTableOffset,
    isLoadingMaxComputeTables,
    maxComputeTableError,
    dbContextSummary,
    dbKnowledgeSummary,
    dbKnowledgeUpdatedAt,
    dbSchemaGraph,
    testConnection: handleTestConnection,
    generateSql: handleGenerateSql,
    previewSql,
    executeSql: handleExecuteDbSql,
    isLoadingDbContext,
    loadDbContext: handleLoadDbContext,
    isLoadingSchemaGraph,
    loadSchemaGraph: handleLoadSchemaGraph,
    fetchDatabaseNames: handleFetchDatabaseNames,
    fetchMaxComputeTables: handleFetchMaxComputeTables,
    buildPayload: buildDbRequestPayload,
    workspaceFilesRef,
  } = useDatabase({
    sessionId,
    currentUser,
    modelProviderConfig,
    onRefreshWorkspace: refreshWorkspace,
  });

  const [savedDbConnections, setSavedDbConnections] = useState<SavedDatabaseConnection[]>([]);
  const [selectedDbSourceIds, setSelectedDbSourceIds] = useState<string[]>([]);
  const [sourceSelectionExplicit, setSourceSelectionExplicit] = useState(false);
  const [showDataSourceDialog, setShowDataSourceDialog] = useState(false);
  const [pendingDataSourceSelection, setPendingDataSourceSelection] = useState<DataSourceSelectionState>({
    selectedDbSourceIds: [],
    allowFilesOnly: false,
    generateContext: false,
  });
  const [dataSourceSelection, setDataSourceSelection] = useState<DataSourceSelectionState>({
    selectedDbSourceIds: [],
    allowFilesOnly: false,
    generateContext: false,
  });
  const [pendingSendOverrideMessage, setPendingSendOverrideMessage] = useState<string | null>(null);
  const [deletingDbConnectionId, setDeletingDbConnectionId] = useState<string | null>(null);
  const [isGeneratingDataProfileReport, setIsGeneratingDataProfileReport] = useState(false);
  const [analysisHistorySettings, setAnalysisHistorySettings] = useState<AnalysisHistorySettings>({
    ...DEFAULT_ANALYSIS_HISTORY_SETTINGS,
  });
  const [analysisHistoryRuns, setAnalysisHistoryRuns] = useState<AnalysisHistoryRunSummary[]>([]);
  const [analysisHistoryStats, setAnalysisHistoryStats] = useState({ total: 0, completed: 0, failed: 0, warning: 0 });
  const [selectedAnalysisHistoryRun, setSelectedAnalysisHistoryRun] = useState<AnalysisHistoryRunSummary | null>(null);
  const [analysisHistoryEvents, setAnalysisHistoryEvents] = useState<AnalysisHistoryEvent[]>([]);
  const [isLoadingAnalysisHistory, setIsLoadingAnalysisHistory] = useState(false);
  const [isLoadingAnalysisHistoryDetail, setIsLoadingAnalysisHistoryDetail] = useState(false);
  const [isSavingAnalysisHistorySettings, setIsSavingAnalysisHistorySettings] = useState(false);
  const [isDeletingAnalysisHistory, setIsDeletingAnalysisHistory] = useState(false);
  const [dataDictionaryEntries, setDataDictionaryEntries] = useState<DataDictionaryKnowledgeEntry[]>([]);
  const [dataDictionaryTotal, setDataDictionaryTotal] = useState(0);
  const [isLoadingDataDictionary, setIsLoadingDataDictionary] = useState(false);
  const [isDeletingDataDictionary, setIsDeletingDataDictionary] = useState(false);
  const [isImportingDataDictionary, setIsImportingDataDictionary] = useState(false);
  const [marketplaceCatalog, setMarketplaceCatalog] = useState<MarketplaceCatalog | null>(null);
  const [isLoadingMarketplace, setIsLoadingMarketplace] = useState(false);
  const [isMarketplaceActionPending, setIsMarketplaceActionPending] = useState(false);
  const [runtimeAnalysisRun, setRuntimeAnalysisRun] = useState<AnalysisHistoryRunSummary | null>(null);
  const [runtimeAnalysisEvents, setRuntimeAnalysisEvents] = useState<AnalysisHistoryEvent[]>([]);
  const [isLoadingRuntimeAnalysisTrace, setIsLoadingRuntimeAnalysisTrace] = useState(false);
  // 发起新分析时记录上一轮 run_id；拉取运行轨迹时排除它，避免上一轮（如模型推理超时）的
  // 运行记录在新 run 创建前被轮询重新回填到右侧轨迹面板。
  const analysisScopeRef = useRef("");
  analysisScopeRef.current = `${currentUser || ""}:${sessionId}`;
  const analysisEpochRef = useRef(0);
  const analysisRetryContextRef = useRef<AnalysisRetryContext | null>(null);
  const runtimeTracePollRef = useRef(0);
  const runtimeTraceInFlightRef = useRef<{ scope: string; epoch: number; poll: number } | null>(null);
  const runtimeTraceExcludeRunIdRef = useRef<string | null>(null);
  const [configSnapshots, setConfigSnapshots] = useState<Array<{
    id: string;
    name: string;
    created_at: string;
    updated_at: string;
    file_count: number;
    paths: string[];
  }>>([]);
  const [isLoadingConfigSnapshots, setIsLoadingConfigSnapshots] = useState(false);
  const [isSavingConfigSnapshot, setIsSavingConfigSnapshot] = useState(false);
  const [loadingConfigSnapshotId, setLoadingConfigSnapshotId] = useState<string | null>(null);
  const [deletingConfigSnapshotId, setDeletingConfigSnapshotId] = useState<string | null>(null);
  const [caseFindingConfigReloadToken, setCaseFindingConfigReloadToken] = useState(0);

  const workspaceDataSourceFiles = useMemo(() => {
    const inputFiles = (node: WorkspaceNode | null): WorkspaceFile[] => {
      if (!node || node.path.startsWith("generated/")) return [];
      if (node.is_dir) return (node.children || []).flatMap(inputFiles);
      return [{ name: node.path, size: node.size || 0, extension: node.extension || "", icon: node.icon || "", download_url: node.download_url || "" }];
    };
    const allFiles = [...new Map([...workspaceFiles, ...inputFiles(workspaceTree as WorkspaceNode | null)].map(file => [file.download_url || file.name, file])).values()];
    return allFiles.filter((file) => {
      const name = String(file.name || "").trim();
      if (!name) {
        return false;
      }
      // 隐藏文件属于系统元数据（如 .encoding_map.json），不计入数据源数量。
      if (name.startsWith(".")) {
        return false;
      }
      const ext = String(file.extension || "").replace(/^\./, "").toLowerCase();
      return Boolean(ext) && DATA_SOURCE_FILE_EXTENSIONS.has(ext);
    });
  }, [workspaceFiles, workspaceTree]);

  const hasWorkspaceDataSource = workspaceDataSourceFiles.length > 0;

  const effectiveSelectedDbSourceIds = useMemo(() => {
    if (!savedDbConnections.length) {
      return [] as string[];
    }
    const validIds = new Set(savedDbConnections.map((item) => item.id));
    return selectedDbSourceIds.filter((id) => validIds.has(id));
  }, [savedDbConnections, selectedDbSourceIds]);

  const selectedDatabaseSources = useMemo(() => {
    if (!savedDbConnections.length || !effectiveSelectedDbSourceIds.length) {
      return [] as SavedDatabaseConnection[];
    }
    const selectedIdSet = new Set(effectiveSelectedDbSourceIds);
    return savedDbConnections.filter((item) => selectedIdSet.has(item.id));
  }, [effectiveSelectedDbSourceIds, savedDbConnections]);

  const casePushAnalysisPrinciples = useMemo(() => {
    return [
      analysisMode === "interactive"
        ? "按分步确认方式推进，在关键分叉点先交代下一步要验证什么。"
        : "按全流程智能体方式推进，但每一步都要说明目的、输入和输出。",
      analysisStrategy ? `当前策略倾向：${analysisStrategy}；请保持与该策略一致的聚焦路径。` : "",
      selfCorrectionEnabled ? "遇到矛盾、异常或空结果时，先自检并修正查询或假设，再继续推进。" : "",
      shortTestEnabled ? "关键假设先用小样本、短时间窗或窄条件做快速验证，再扩展全量。" : "",
      taskDecompositionEnabled ? "复杂目标拆成主体识别、行为建模、候选召回、证据验证、风险扩展等子任务逐步完成。" : "",
      explainabilityEnabled ? "输出需要包含判断依据、命中字段、阈值、对比逻辑与证据链，避免黑箱结论。" : "",
      efficientProcessingEnabled ? "优先复用中间结果，避免重复检索；能并行的召回和对比尽量并行。" : "",
      deadLoopDetectionEnabled ? "若多轮检索没有新增证据，要主动切换字段、时间窗或分析路径，避免陷入重复尝试。" : "",
    ].filter(Boolean);
  }, [
    analysisMode,
    analysisStrategy,
    deadLoopDetectionEnabled,
    efficientProcessingEnabled,
    explainabilityEnabled,
    selfCorrectionEnabled,
    shortTestEnabled,
    taskDecompositionEnabled,
  ]);

  const hasSelectedDataSource = selectedDatabaseSources.length > 0 || hasWorkspaceDataSource;
  const hasReusableDbConfig = useMemo(() => {
    if (savedDbConnections.length > 0) {
      return true;
    }
    return Boolean(String(dbConfig.database || "").trim());
  }, [dbConfig.database, savedDbConnections.length]);
  const hasKnowledgeSeed = useMemo(() => {
    return workspaceDataSourceFiles.length > 0;
  }, [workspaceDataSourceFiles.length]);
  const isDbReady = isDbTested || hasReusableDbConfig;
  const canUseKnowledgeCard = hasKnowledgeSeed;
  const knowledgeCardTitle = canUseKnowledgeCard
    ? (isDbReady
        ? "生成上传文件语义上下文，并尝试与已选数据库字段建立映射"
        : "生成上传文件语义上下文；如已连接数据库会自动补充字段映射")
    : "请先上传数据文件；如已连接数据库，生成时会自动补充字段关联";

  const isModelProviderConfigured = useMemo(() => {
    const normalized = normalizeModelProviderEntry(modelProviderConfig);
    const baseUrl = String(normalized.baseUrl || "").trim();
    const modelName = String(normalized.model || "").trim();
    if (!baseUrl || !modelName || modelName === "your-model-name") {
      return false;
    }

    if (isCpuOnlyStartupMode && isLocalModelProvider(normalized)) {
      return false;
    }

    const providerType = String(normalized.providerType || "").toLowerCase();
    const requiresApiKey =
      !normalized.isLocal && !["deepanalyze", "ollama"].includes(providerType);
    const isServerManagedRemoteProvider =
      normalizeComparableUrl(baseUrl) === normalizeComparableUrl(serverDefaultProviderState.baseUrl) &&
      serverDefaultProviderState.hasApiKey;
    if (requiresApiKey && !String(normalized.apiKey || "").trim() && !isServerManagedRemoteProvider) {
      return false;
    }
    return true;
  }, [isCpuOnlyStartupMode, modelProviderConfig, serverDefaultProviderState]);

  useEffect(() => {
    if (!isCpuOnlyStartupMode) {
      return;
    }

    const normalized = normalizeModelProviderEntry(modelProviderConfig);
    if (!isLocalModelProvider(normalized)) {
      return;
    }

    const fallback = sanitizeModelProviderForStartupMode(normalized, startupMode);
    setModelProviderConfig(fallback);
    setModelHeadersInput(stringifyModelHeaders(fallback.headers));
    setAvailableModels([]);
  }, [isCpuOnlyStartupMode, modelProviderConfig, startupMode]);

  useEffect(() => {
    if (!isCpuOnlyStartupMode) {
      return;
    }

    const normalized = normalizeModelProviderEntry(vectorModelProviderConfig);
    if (!isLocalModelProvider(normalized)) {
      return;
    }

    const fallback = sanitizeModelProviderForStartupMode(normalized, startupMode);
    setVectorModelProviderConfig(fallback);
    setVectorModelHeadersInput(stringifyModelHeaders(fallback.headers));
    setVectorAvailableModels([]);
  }, [isCpuOnlyStartupMode, startupMode, vectorModelProviderConfig]);

  useEffect(() => {
    if (!isCpuOnlyStartupMode) {
      return;
    }

    const normalized = normalizeModelProviderEntry(parsingModelProviderConfig);
    if (!isLocalModelProvider(normalized)) {
      return;
    }

    const fallback = sanitizeModelProviderForStartupMode(normalized, startupMode);
    setParsingModelProviderConfig(fallback);
    setParsingModelHeadersInput(stringifyModelHeaders(fallback.headers));
    setParsingAvailableModels([]);
  }, [isCpuOnlyStartupMode, parsingModelProviderConfig, startupMode]);

  const blockLocalModelInCpuMode = useCallback(
    (config: ModelProviderConfig) => {
      if (!isCpuOnlyStartupMode || !isLocalModelProvider(normalizeModelProviderEntry(config))) {
        return false;
      }

      toast({
        description: "ONLY CPU 启动模式已禁用本地 MLX / vLLM，请改用远程 API 模型。",
        variant: "destructive",
        placement: "system",
      });
      setSystemSettingsTab("model");
      setShowSystemSettings(true);
      return true;
    },
    [isCpuOnlyStartupMode, toast]
  );

  useEffect(() => {
    workspaceFilesRef.current = workspaceFiles;
  }, [workspaceFiles, workspaceFilesRef]);

  // 项目管理
  const {
    projectName, setProjectName,
    showSaveDialog, setShowSaveDialog,
    showProjectManager, setShowProjectManager,
    userProjects,
    saveConfirmOpen, setSaveConfirmOpen,
    pendingSaveData, setPendingSaveData,
    exportingProjectId,
    saveProject, loadProject, deleteProject, exportProject, listProjects,
  } = useProjects({
    isLoggedIn, currentUser, sessionId, messages, sideGuidanceHistory,
    setSessionId, setMessages, setSideGuidanceHistory,
    onRefreshWorkspace: refreshWorkspace,
    clearWorkspace: async (sid: string, username: string) => {
      await fetch(`${API_URLS.WORKSPACE_CLEAR}?session_id=${sid}&username=${username}`, { method: "DELETE" });
    },
    showAuthModal: () => setShowAuthModal(true),
    CHAT_STORAGE_KEY,
    suppressWorkspaceRefreshCount,
  });

  // TaskTree 交互式任务选择对话框状态
  const [showTaskTreeDialog, setShowTaskTreeDialog] = useState(false);
  const [taskTreeData, setTaskTreeData] = useState<TaskTreeNode[] | null>(null);
  const [selectedTasks, setSelectedTasks] = useState<Set<string>>(new Set());
  // 报告类型选择状态
  const [reportTypes, setReportTypes] = useState<string[]>(() => [...DEFAULT_REPORT_TYPES]);
  const [showReportTypePicker, setShowReportTypePicker] = useState(false);
  const [pendingReportTypes, setPendingReportTypes] = useState<string[]>(() => [...DEFAULT_REPORT_TYPES]);
  // 分析语言选择状态
  const [analysisLanguage, setAnalysisLanguage] = useState<AnalysisLanguage>("zh-CN");
  const [showLanguagePicker, setShowLanguagePicker] = useState(false);
  const [pendingAnalysisLanguage, setPendingAnalysisLanguage] = useState<AnalysisLanguage>("zh-CN");
  // 雨途斩棘录知识库
  const {
    showYutuPanel, setShowYutuPanel,
    yutuHtmlContent,
    yutuRecords, setYutuRecords,
    searchKeyword, setSearchKeyword,
    editRecord, setEditRecord, showEditDialog, setShowEditDialog,
    showDeleteConfirm, setShowDeleteConfirm,
    yutuViewAsRegular, setYutuViewAsRegular,
    showOrganizePreview, setShowOrganizePreview,
    organizedRecords, setOrganizedRecords,
    isOrganizing, organizingProgress, setOrganizingProgress,
    organizeProgressPercent, setOrganizeProgressPercent,
    hasAnalysisCompleted, setHasAnalysisCompleted,
    knowledgeBaseEnabled, setKnowledgeBaseEnabled,
    externalKnowledgeEnabled, setExternalKnowledgeEnabled,
    isRecordingKnowledge, setIsRecordingKnowledge,
    loadYutuHtml, loadYutuRecords,
    saveRecord: handleSaveYutuRecord,
    updateRecord: handleUpdateYutuRecord,
    deleteRecord: handleDeleteYutuRecord,
    organizeNotes: organizeYutuNotes,
  } = useKnowledgeBase({ currentUser });
  const createDefaultKnowledgeConnectors = (): KnowledgeConnectorConfig[] => ([
    {
      id: "ragflow",
      type: "ragflow",
      label: "RagFlow",
      description: "RagFlow HTTP API",
      enabled: false,
      base_url: "http://localhost:9380",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/api/health",
      query_path: "/api/v1/retrieval",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "fastgpt",
      type: "fastgpt",
      label: "FastGPT",
      description: "FastGPT 知识库检索接口",
      enabled: false,
      base_url: "http://localhost:3001",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/api/system/version",
      query_path: "/api/core/dataset/searchTest",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "flowise",
      type: "flowise",
      label: "Flowise",
      description: "Flowise Chatflow / Prediction API",
      enabled: false,
      base_url: "http://localhost:3001",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/api/v1/ping",
      query_path: "/api/v1/prediction",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "qdrant",
      type: "qdrant",
      label: "Qdrant",
      description: "Qdrant 向量库",
      enabled: false,
      base_url: "http://localhost:6333",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/collections",
      query_path: "",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "milvus",
      type: "milvus",
      label: "Milvus",
      description: "Milvus / Zilliz 向量库",
      enabled: false,
      base_url: "",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/healthz",
      query_path: "",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "localhost",
      port: "19530",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "weaviate",
      type: "weaviate",
      label: "Weaviate",
      description: "Weaviate 向量检索接口",
      enabled: false,
      base_url: "http://localhost:8080",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/v1/meta",
      query_path: "",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "pgvector",
      type: "pgvector",
      label: "pgvector",
      description: "PostgreSQL + pgvector",
      enabled: false,
      base_url: "",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "",
      query_path: "",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "localhost",
      port: "5432",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "elasticsearch",
      type: "elasticsearch",
      label: "Elasticsearch",
      description: "Elasticsearch / OpenSearch",
      enabled: false,
      base_url: "http://localhost:9200",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/_cluster/health",
      query_path: "",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "generic_http",
      type: "generic_http",
      label: "Generic HTTP",
      description: "通用 HTTP 检索/知识服务",
      enabled: false,
      base_url: "http://localhost:8088",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/health",
      query_path: "/query",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
    {
      id: "mcp",
      type: "mcp",
      label: "MCP Connector",
      description: "MCP HTTP / SSE / stdio 连接器",
      enabled: false,
      base_url: "http://localhost:8081",
      api_key: "",
      has_api_key: false,
      search_path: "",
      health_path: "/health",
      query_path: "/mcp",
      workflow_id: "",
      dataset_id: "",
      resource_mode: "workflow",
      host: "",
      port: "",
      database: "",
      username: "",
      password: "",
      has_password: false,
      collection_name: "",
      index_name: "",
      transport: "http",
      notes: "",
    },
  ]);
  const [showKnowledgeSettings, setShowKnowledgeSettings] = useState(false); // 知识库设置弹窗
  const [knowledgePreferredView, setKnowledgePreferredView] = useState<"html" | "table">("html");
  const [showKnowledgeHints, setShowKnowledgeHints] = useState(true);
  const [autoOpenYutuAfterAnalysis, setAutoOpenYutuAfterAnalysis] = useState(false);
  const [knowledgeSettingsLoaded, setKnowledgeSettingsLoaded] = useState(false);
  const [isLoadingKnowledgeConfig, setIsLoadingKnowledgeConfig] = useState(false);
  const [isSavingKnowledgeConfig, setIsSavingKnowledgeConfig] = useState(false);
  const [knowledgeTestTarget, setKnowledgeTestTarget] = useState<string | null>(null);
  const [knowledgeTestResults, setKnowledgeTestResults] = useState<Record<string, { status: string; message: string; tested_at: string | null }>>({});
  const [knowledgeConnectorDiscovery, setKnowledgeConnectorDiscovery] = useState<KnowledgeConnectorDiscoveryMap>({});
  const [onyxConfig, setOnyxConfig] = useState({
    enabled: false,
    base_url: "http://localhost:3000",
    api_key: "",
    search_path: "/api/chat/search",
    has_api_key: false,
  });
  const [difyConfig, setDifyConfig] = useState({
    enabled: false,
    base_url: "http://localhost/v1",
    api_key: "",
    resource_mode: "auto" as "auto" | "workflow" | "dataset",
    workflow_id: "",
    dataset_id: "",
    has_api_key: false,
  });
  const [knowledgeConnectors, setKnowledgeConnectors] = useState<KnowledgeConnectorConfig[]>(createDefaultKnowledgeConnectors());

  useEffect(() => {
    const isSystemSurfaceOpen =
      showSystemSettings || showCaseFindingWorkbench || showSettingsDialog || showDatabaseDialog || showKnowledgeSettings;
    setToastPlacementScope(isSystemSurfaceOpen ? "system" : "user");

    return () => setToastPlacementScope("user");
  }, [showSystemSettings, showCaseFindingWorkbench, showSettingsDialog, showDatabaseDialog, showKnowledgeSettings]);

  const getModelRoleLabel = (role: ModelConfigRole) => {
    return MODEL_CONFIG_ROLE_OPTIONS.find((item) => item.id === role)?.label || "模型";
  };

  const getModelRoleConfig = (role: ModelConfigRole) => {
    switch (role) {
      case "vector":
        return vectorModelProviderConfig;
      case "parsing":
        return parsingModelProviderConfig;
      case "analysis":
      default:
        return modelProviderConfig;
    }
  };

  const getModelRoleLibrary = (role: ModelConfigRole) => {
    switch (role) {
      case "vector":
        return vectorModelProviderLibrary;
      case "parsing":
        return parsingModelProviderLibrary;
      case "analysis":
      default:
        return modelProviderLibrary;
    }
  };

  const setModelProviderConfigByRole = (
    role: ModelConfigRole,
    value: React.SetStateAction<ModelProviderConfig>
  ) => {
    switch (role) {
      case "vector":
        setVectorModelProviderConfig(value);
        break;
      case "parsing":
        setParsingModelProviderConfig(value);
        break;
      case "analysis":
      default:
        setModelProviderConfig(value);
        break;
    }
  };

  const setModelProviderLibraryByRole = (
    role: ModelConfigRole,
    value: React.SetStateAction<Record<string, ModelProviderConfig>>
  ) => {
    switch (role) {
      case "vector":
        setVectorModelProviderLibrary(value);
        break;
      case "parsing":
        setParsingModelProviderLibrary(value);
        break;
      case "analysis":
      default:
        setModelProviderLibrary(value);
        break;
    }
  };

  const setModelHeadersInputByRole = (role: ModelConfigRole, value: string) => {
    switch (role) {
      case "vector":
        setVectorModelHeadersInput(value);
        break;
      case "parsing":
        setParsingModelHeadersInput(value);
        break;
      case "analysis":
      default:
        setModelHeadersInput(value);
        break;
    }
  };

  const setShowRawModelHeadersByRole = (role: ModelConfigRole, value: boolean) => {
    switch (role) {
      case "vector":
        setShowRawVectorModelHeaders(value);
        break;
      case "parsing":
        setShowRawParsingModelHeaders(value);
        break;
      case "analysis":
      default:
        setShowRawModelHeaders(value);
        break;
    }
  };

  const setAvailableModelsByRole = (
    role: ModelConfigRole,
    value: React.SetStateAction<string[]>
  ) => {
    switch (role) {
      case "vector":
        setVectorAvailableModels(value);
        break;
      case "parsing":
        setParsingAvailableModels(value);
        break;
      case "analysis":
      default:
        setAvailableModels(value);
        break;
    }
  };

  const setIsFetchingModelListByRole = (role: ModelConfigRole, value: boolean) => {
    switch (role) {
      case "vector":
        setIsFetchingVectorModelList(value);
        break;
      case "parsing":
        setIsFetchingParsingModelList(value);
        break;
      case "analysis":
      default:
        setIsFetchingModelList(value);
        break;
    }
  };

  const setIsTestingModelConnectionByRole = (role: ModelConfigRole, value: boolean) => {
    switch (role) {
      case "vector":
        setIsTestingVectorModelConnection(value);
        break;
      case "parsing":
        setIsTestingParsingModelConnection(value);
        break;
      case "analysis":
      default:
        setIsTestingModelConnection(value);
        break;
    }
  };

  const setModelTestStatusByRole = (
    role: ModelConfigRole,
    value: React.SetStateAction<{
      status: string;
      message: string;
      testedAt: string | null;
      latencyMs?: number | null;
      responseExcerpt?: string;
    }>
  ) => {
    switch (role) {
      case "vector":
        setVectorModelTestStatus(value);
        break;
      case "parsing":
        setParsingModelTestStatus(value);
        break;
      case "analysis":
      default:
        setModelTestStatus(value);
        break;
    }
  };

  const getModelRolePersistence = (role: ModelConfigRole) => {
    const normalizedCurrent = normalizeModelProviderEntry(getModelRoleConfig(role));
    const providers = orderModelProviders(getModelRoleLibrary(role));
    return { normalizedCurrent, providers };
  };

  const applyModelPresetForRole = (role: ModelConfigRole, presetId: string) => {
    const library = getModelRoleLibrary(role);
    const nextConfig = library[presetId]
      ? cloneModelProviderConfig(library[presetId])
      : sanitizeModelProviderForStartupMode(
          MODEL_PROVIDER_PRESETS.find((item) => item.id === presetId) || MODEL_PROVIDER_PRESETS[0]
        );

    setModelProviderConfigByRole(role, nextConfig);
    setModelHeadersInputByRole(role, stringifyModelHeaders(nextConfig.headers));
  };

  const handleFetchModelListForRole = async (
    role: ModelConfigRole,
    configOverride?: ModelProviderConfig | null
  ) => {
    const currentConfig = normalizeModelProviderEntry(
      configOverride || getModelRoleConfig(role)
    );
    if (blockLocalModelInCpuMode(currentConfig)) {
      return;
    }

    setIsFetchingModelListByRole(role, true);
    try {
      const response = await fetch(API_URLS.MODEL_LIST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config: currentConfig }),
      });
      const data = await response.json();
      if (data.success) {
        const models = Array.isArray(data.models) ? data.models.filter(Boolean) : [];
        setAvailableModelsByRole(role, models);
        if (data.selected_model && !models.includes(data.selected_model)) {
          setAvailableModelsByRole(role, (prev) => [data.selected_model, ...prev]);
        }
        setModelTestStatusByRole(role, {
          status: "success",
          message: data.message || "模型列表获取成功",
          testedAt: data.tested_at || new Date().toISOString(),
          latencyMs: typeof data.latency_ms === "number" ? data.latency_ms : null,
          responseExcerpt: "",
        });
        if (data.selected_model && !configOverride) {
          setModelProviderConfigByRole(role, (prev) => ({ ...prev, model: data.selected_model }));
        }
        toast({ description: `${getModelRoleLabel(role)}${data.message || "模型列表获取成功"}`, placement: "system" });
      } else {
        setModelTestStatusByRole(role, {
          status: "failed",
          message: data.message || "模型列表获取失败",
          testedAt: new Date().toISOString(),
          latencyMs: null,
          responseExcerpt: "",
        });
        toast({ description: `${getModelRoleLabel(role)}${data.message || "模型列表获取失败"}`, variant: "destructive", placement: "system" });
      }
    } catch (error) {
      console.error("Fetch model list error:", error);
      setModelTestStatusByRole(role, {
        status: "failed",
        message: "模型列表请求失败",
        testedAt: new Date().toISOString(),
        latencyMs: null,
        responseExcerpt: "",
      });
      toast({ description: `${getModelRoleLabel(role)}模型列表请求失败`, variant: "destructive", placement: "system" });
    } finally {
      setIsFetchingModelListByRole(role, false);
    }
  };

  const handleTestModelConnectionForRole = async (
    role: ModelConfigRole,
    configOverride?: ModelProviderConfig | null
  ) => {
    const currentConfig = normalizeModelProviderEntry(
      configOverride || getModelRoleConfig(role)
    );
    if (blockLocalModelInCpuMode(currentConfig)) {
      return;
    }

    setIsTestingModelConnectionByRole(role, true);
    setModelTestStatusByRole(role, (prev) => ({
      ...prev,
      status: "testing",
      message: "正在进行模型连通测试...",
      latencyMs: null,
      responseExcerpt: "",
    }));
    try {
      const response = await fetch(API_URLS.MODEL_TEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config: currentConfig, role }),
      });
      const data = await response.json();
      const latencyMs = typeof data.latency_ms === "number" ? data.latency_ms : null;
      const nextStatus: ModelConnectionStatus = data.success ? "success" : "failed";
      const message = data.message || (data.success ? "模型连通测试成功" : "模型连通测试失败");
      setModelTestStatusByRole(role, {
        status: nextStatus,
        message,
        testedAt: data.tested_at || new Date().toISOString(),
        latencyMs,
        responseExcerpt: String(data.response_excerpt || "").trim(),
      });
      if (!configOverride) {
        setModelProviderConfigByRole(role, (prev) => ({
          ...prev,
          connectionStatus: nextStatus,
          testedAt: data.tested_at || new Date().toISOString(),
        }));
      }
      const toastMessage =
        latencyMs === null || /响应时间|latency/i.test(message)
          ? message
          : `${message}，响应时间 ${latencyMs} ms`;
      toast({
        description: `${getModelRoleLabel(role)}${toastMessage}`,
        variant: data.success ? "default" : "destructive",
        placement: "system",
      });
    } catch (error) {
      console.error("Model connection test error:", error);
      setModelTestStatusByRole(role, {
        status: "failed",
        message: "模型连通测试请求失败",
        testedAt: new Date().toISOString(),
        latencyMs: null,
        responseExcerpt: "",
      });
      if (!configOverride) {
        setModelProviderConfigByRole(role, (prev) => ({
          ...prev,
          connectionStatus: "failed",
          testedAt: new Date().toISOString(),
        }));
      }
      toast({ description: `${getModelRoleLabel(role)}模型连通测试请求失败`, variant: "destructive", placement: "system" });
    } finally {
      setIsTestingModelConnectionByRole(role, false);
    }
  };

  const generateCustomModelId = () =>
    `custom-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

  const resolveUniqueModelLabel = (
    library: Record<string, ModelProviderConfig>,
    baseLabel: string,
    excludeId?: string | null
  ) => {
    const existing = new Set(
      Object.values(library)
        .filter((item) => item.id !== excludeId)
        .map((item) => String(item.label || "").trim().toLowerCase())
        .filter(Boolean)
    );
    if (!existing.has(baseLabel.trim().toLowerCase())) return baseLabel;
    let suffix = 2;
    while (existing.has(`${baseLabel} (${suffix})`.toLowerCase())) suffix += 1;
    return `${baseLabel} (${suffix})`;
  };

  const handleSaveModelConfigForRole = async (role: ModelConfigRole) => {
    const normalizedCurrent = normalizeModelProviderEntry(getModelRoleConfig(role));
    if (blockLocalModelInCpuMode(normalizedCurrent)) {
      return;
    }

    const library = getModelRoleLibrary(role);
    const currentId = String(normalizedCurrent.id || "");
    // 仅当表单当前载入的就是某个已保存条目时原地更新；否则一律新建独立条目
    const updateId = currentId.startsWith("custom-") && library[currentId] ? currentId : null;

    const userLabel = String(normalizedCurrent.label || "").trim();
    const model = String(normalizedCurrent.model || "").trim();
    const familyLabel = getModelProviderFamilyLabel(normalizedCurrent);
    const autoLabel = model ? `${familyLabel} · ${model}` : familyLabel;

    if (userLabel) {
      const duplicate = Object.values(library).some(
        (item) =>
          item.id !== updateId &&
          String(item.label || "").trim().toLowerCase() === userLabel.toLowerCase()
      );
      if (duplicate) {
        toast({
          description: `显示名称“${userLabel}”已存在，请改名后保存，或使用「另存为」命名。`,
          variant: "destructive",
          placement: "system",
        });
        return;
      }
    }
    const finalLabel = userLabel || resolveUniqueModelLabel(library, autoLabel, updateId);

    const testStatus = getModelTestStatusByRole(role);
    const connectionStatus: ModelConnectionStatus =
      testStatus.status === "success"
        ? "success"
        : testStatus.status === "failed"
          ? "failed"
          : normalizedCurrent.connectionStatus || "untested";

    let savedId: string;
    let savedConfig: ModelProviderConfig;
    let nextLibrary: Record<string, ModelProviderConfig>;
    let isUpdate = false;

    if (updateId) {
      const existing = library[updateId];
      savedConfig = cloneModelProviderConfig({
        ...normalizedCurrent,
        id: existing.id,
        label: finalLabel,
        providerLabel: familyLabel,
        enabled: existing.enabled !== false,
        connectionStatus,
        testedAt: testStatus.testedAt || normalizedCurrent.testedAt || null,
      });
      nextLibrary = { ...library, [updateId]: savedConfig };
      savedId = updateId;
      isUpdate = true;
    } else {
      const newId = generateCustomModelId();
      savedConfig = cloneModelProviderConfig({
        ...normalizedCurrent,
        id: newId,
        label: finalLabel,
        providerLabel: familyLabel,
        enabled: true,
        connectionStatus,
        testedAt: testStatus.testedAt || normalizedCurrent.testedAt || null,
      });
      nextLibrary = { ...library, [newId]: savedConfig };
      savedId = newId;
    }

    setModelProviderLibraryByRole(role, nextLibrary);
    setModelProviderConfigByRole(role, cloneModelProviderConfig(savedConfig));
    setModelHeadersInputByRole(role, stringifyModelHeaders(savedConfig.headers));

    const persisted = await persistModelRoleToStore(role, nextLibrary, savedId);
    toast({
      description: isUpdate
        ? `已更新模型“${savedConfig.label}”并设为当前${getModelRoleLabel(role)}`
        : persisted
          ? `已保存模型“${savedConfig.label}”并设为当前${getModelRoleLabel(role)}`
          : `已保存模型“${savedConfig.label}”（仅浏览器保存）`,
      placement: "system",
    });
  };

  const handleSaveModelEditForRole = async (
    role: ModelConfigRole,
    modelId: string,
    config: ModelProviderConfig
  ): Promise<{ ok: boolean; message: string }> => {
    const library = getModelRoleLibrary(role);
    const existing = library[modelId];
    if (!existing) {
      return { ok: false, message: "该模型已被删除，无法保存。" };
    }
    const normalized = normalizeModelProviderEntry(config);
    if (blockLocalModelInCpuMode(normalized)) {
      return { ok: false, message: "CPU 模式下无法保存本地模型。" };
    }
    const label = String(normalized.label || "").trim() || String(existing.label || "").trim();
    if (!label) {
      return { ok: false, message: "名称不能为空。" };
    }
    const duplicate = Object.values(library).some(
      (item) =>
        item.id !== modelId &&
        String(item.label || "").trim().toLowerCase() === label.toLowerCase()
    );
    if (duplicate) {
      return { ok: false, message: `显示名称“${label}”已存在，请使用不重复的名称。` };
    }
    const testStatus = getModelTestStatusByRole(role);
    const connectionStatus: ModelConnectionStatus =
      testStatus.status === "success"
        ? "success"
        : testStatus.status === "failed"
          ? "failed"
          : normalized.connectionStatus || existing.connectionStatus || "untested";
    const saved = cloneModelProviderConfig({
      ...normalized,
      id: existing.id,
      label,
      providerLabel: getModelProviderFamilyLabel(normalized),
      enabled: existing.enabled !== false,
      connectionStatus,
      testedAt: testStatus.testedAt || normalized.testedAt || existing.testedAt || null,
    });
    const nextLibrary = { ...library, [modelId]: saved };
    setModelProviderLibraryByRole(role, nextLibrary);
    if (getModelRoleConfig(role).id === modelId) {
      // 该条目当前正被启用：同步刷新运行时配置，使修改立即生效
      setModelProviderConfigByRole(role, cloneModelProviderConfig(saved));
      setModelHeadersInputByRole(role, stringifyModelHeaders(saved.headers));
    }
    const persisted = await persistModelRoleToStore(role, nextLibrary, getModelRoleConfig(role).id);
    return {
      ok: true,
      message: persisted ? `已更新模型“${label}”` : `已更新模型“${label}”（仅浏览器保存）`,
    };
  };

  const getModelTestStatusByRole = (role: ModelConfigRole) => {
    switch (role) {
      case "vector":
        return vectorModelTestStatus;
      case "parsing":
        return parsingModelTestStatus;
      case "analysis":
      default:
        return modelTestStatus;
    }
  };

  const persistModelRoleToStore = async (
    role: ModelConfigRole,
    library: Record<string, ModelProviderConfig>,
    selectedId: string
  ) => {
    // 列表顺序稳定为插入顺序；selectedId 必须指向已保存条目，否则回退首项
    const providers = orderModelProviders(library);
    const effectiveSelectedId = library[selectedId] ? selectedId : providers[0]?.id || selectedId || "";
    if (role === "analysis" && typeof window !== "undefined") {
      localStorage.setItem(
        MODEL_PROVIDER_STORE_KEY,
        JSON.stringify({ selectedId: effectiveSelectedId, providers })
      );
      const activeConfig = providers.find((item) => item.id === effectiveSelectedId);
      if (activeConfig) {
        localStorage.setItem("modelProviderConfig", JSON.stringify(activeConfig));
      }
    }
    try {
      await fetch(`${API_URLS.CONFIG_MODELS_SAVE}?username=${currentUser || "default"}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: currentUser || "default",
          roles: {
            [role]: {
              selected_id: effectiveSelectedId,
              providers,
            },
          },
        }),
      });
      return true;
    } catch {
      return false;
    }
  };

  const handleSaveModelAsForRole = async (
    role: ModelConfigRole,
    name: string,
    configOverride?: ModelProviderConfig | null
  ): Promise<{ ok: boolean; message: string }> => {
    const trimmedName = String(name || "").trim();
    if (!trimmedName) {
      return { ok: false, message: "名称不能为空。" };
    }
    const library = getModelRoleLibrary(role);
    const duplicate = Object.values(library).some(
      (item) => String(item.label || "").trim().toLowerCase() === trimmedName.toLowerCase()
    );
    if (duplicate) {
      return { ok: false, message: `名称“${trimmedName}”已存在，请使用不重复的名称。` };
    }
    const currentConfig = normalizeModelProviderEntry(
      configOverride || getModelRoleConfig(role)
    );
    if (blockLocalModelInCpuMode(currentConfig)) {
      return { ok: false, message: "CPU 模式下无法保存本地模型。" };
    }
    const testStatus = getModelTestStatusByRole(role);
    const connectionStatus: ModelConnectionStatus =
      testStatus.status === "success"
        ? "success"
        : testStatus.status === "failed"
          ? "failed"
          : currentConfig.connectionStatus || "untested";
    const newId = generateCustomModelId();
    const saved = cloneModelProviderConfig({
      ...currentConfig,
      id: newId,
      label: trimmedName,
      providerLabel: getModelProviderFamilyLabel(currentConfig),
      enabled: true,
      connectionStatus,
      testedAt: testStatus.testedAt || currentConfig.testedAt || null,
    });
    const nextLibrary = { ...library, [newId]: saved };
    setModelProviderLibraryByRole(role, nextLibrary);
    setModelProviderConfigByRole(role, cloneModelProviderConfig(saved));
    setModelHeadersInputByRole(role, stringifyModelHeaders(saved.headers));
    const persisted = await persistModelRoleToStore(role, nextLibrary, newId);
    return {
      ok: persisted,
      message: persisted
        ? `已保存为“${trimmedName}”并设为当前启用。`
        : `已保存为“${trimmedName}”（仅浏览器保存）。`,
    };
  };

  const handleToggleModelEnabledForRole = async (
    role: ModelConfigRole,
    modelId: string,
    enabled: boolean
  ) => {
    const library = getModelRoleLibrary(role);
    const target = library[modelId];
    if (!target) return;
    const nextLibrary = {
      ...library,
      [modelId]: { ...target, enabled },
    };
    setModelProviderLibraryByRole(role, nextLibrary);
    await persistModelRoleToStore(role, nextLibrary, getModelRoleConfig(role).id);
    toast({
      description: `${enabled ? "已启用" : "已停用"}模型“${target.label || target.model || modelId}”`,
      placement: "system",
    });
  };

  const handleApplySavedModelForRole = async (role: ModelConfigRole, modelId: string) => {
    const library = getModelRoleLibrary(role);
    const target = library[modelId];
    if (!target) return;
    const applied = cloneModelProviderConfig(target);
    setModelProviderConfigByRole(role, applied);
    setModelHeadersInputByRole(role, stringifyModelHeaders(applied.headers));
    setAvailableModelsByRole(role, []);
    setModelTestStatusByRole(role, {
      status: target.connectionStatus || "untested",
      message:
        target.connectionStatus === "success"
          ? "该模型已连通测试成功"
          : target.connectionStatus === "failed"
            ? "该模型曾连通测试失败"
            : "已应用模型，请重新连通测试",
      testedAt: target.testedAt || null,
      latencyMs: null,
      responseExcerpt: "",
    });
    await persistModelRoleToStore(role, library, modelId);
    toast({
      description: `已启用模型“${target.label || target.model || modelId}”`,
      placement: "system",
    });
  };

  const handleDeleteSavedModelForRole = async (role: ModelConfigRole, modelId: string) => {
    const library = getModelRoleLibrary(role);
    if (!library[modelId]) return;
    const nextLibrary = { ...library };
    delete nextLibrary[modelId];
    const remaining = Object.values(nextLibrary);
    const currentId = getModelRoleConfig(role).id;
    const nextSelectedId = currentId === modelId ? (remaining[0]?.id || "") : currentId;
    setModelProviderLibraryByRole(role, nextLibrary);
    if (currentId === modelId && remaining[0]) {
      setModelProviderConfigByRole(role, cloneModelProviderConfig(remaining[0]));
      setModelHeadersInputByRole(role, stringifyModelHeaders(remaining[0].headers));
      setAvailableModelsByRole(role, []);
      setModelTestStatusByRole(role, {
        status: remaining[0].connectionStatus || "untested",
        message: "已切换到剩余模型，请重新连通测试",
        testedAt: remaining[0].testedAt || null,
        latencyMs: null,
        responseExcerpt: "",
      });
    }
    await persistModelRoleToStore(role, nextLibrary, nextSelectedId);
    toast({ description: "已删除模型配置", placement: "system" });
  };

  const handleTestSavedModelForRole = async (role: ModelConfigRole, modelId: string) => {
    const library = getModelRoleLibrary(role);
    const target = library[modelId];
    if (!target) return;
    if (blockLocalModelInCpuMode(target)) return;
    const configToTest = normalizeModelProviderEntry(target);
    const label = target.label || target.model || modelId;
    try {
      const response = await fetch(API_URLS.MODEL_TEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config: configToTest, role }),
      });
      const data = await response.json();
      const nextStatus: ModelConnectionStatus = data.success ? "success" : "failed";
      const testedAt = data.tested_at || new Date().toISOString();
      const nextLibrary = {
        ...library,
        [modelId]: {
          ...target,
          connectionStatus: nextStatus,
          testedAt,
        },
      };
      setModelProviderLibraryByRole(role, nextLibrary);
      await persistModelRoleToStore(role, nextLibrary, getModelRoleConfig(role).id);
      toast({
        description: `${getModelRoleLabel(role)}“${label}”${data.success ? "连通测试成功" : "连通测试失败"}`,
        variant: data.success ? "default" : "destructive",
        placement: "system",
      });
    } catch {
      const nextLibrary = {
        ...library,
        [modelId]: {
          ...target,
          connectionStatus: "failed" as ModelConnectionStatus,
          testedAt: new Date().toISOString(),
        },
      };
      setModelProviderLibraryByRole(role, nextLibrary);
      await persistModelRoleToStore(role, nextLibrary, getModelRoleConfig(role).id);
      toast({
        description: `${getModelRoleLabel(role)}“${label}”连通测试请求失败`,
        variant: "destructive",
        placement: "system",
      });
    }
  };

  const handleSwitchActiveModel = async (modelId: string) => {
    await handleApplySavedModelForRole("analysis", modelId);
  };

  // 分析模型实际收到流式回传时，把连通状态置为 success（绿），
  // 使「未经测试（蓝）」的模型在真正被使用并获得响应后自动转绿。
  const markAnalysisModelConnected = () => {
    const current = normalizeModelProviderEntry(modelProviderConfig);
    if (current.connectionStatus === "success") return;
    const testedAt = new Date().toISOString();
    const nextConfig = {
      ...current,
      connectionStatus: "success" as ModelConnectionStatus,
      testedAt,
    };
    setModelProviderConfig(nextConfig);
    const library = getModelRoleLibrary("analysis");
    const entry = library[current.id];
    if (entry) {
      const nextLibrary = {
        ...library,
        [current.id]: {
          ...entry,
          connectionStatus: "success" as ModelConnectionStatus,
          testedAt,
        },
      };
      setModelProviderLibraryByRole("analysis", nextLibrary);
      void persistModelRoleToStore("analysis", nextLibrary, nextConfig.id);
    }
  };

  const getModelDotClass = (dot: ReturnType<typeof getModelConnectionDot>) => {
    switch (dot) {
      case "green":
        return "bg-green-500";
      case "red":
        return "bg-red-500";
      case "blue":
        return "bg-blue-500";
      default:
        return "bg-gray-300 dark:bg-gray-600";
    }
  };

  const applyModelPreset = (presetId: string) => {
    applyModelPresetForRole("analysis", presetId);
  };

  const handleFetchModelList = async () => {
    await handleFetchModelListForRole("analysis");
  };

  const handleTestModelConnection = async () => {
    await handleTestModelConnectionForRole("analysis");
  };

  const handleSaveModelConfig = async () => {
    await handleSaveModelConfigForRole("analysis");
  };

  const applyModelRoleStateToFrontend = (
    role: ModelConfigRole,
    roleState?: Partial<ModelProviderRoleState> | null
  ) => {
    const resolved = resolveModelRoleState(roleState, startupMode);
    setModelProviderLibraryByRole(role, resolved.library);
    setModelProviderConfigByRole(role, resolved.config);
    setModelHeadersInputByRole(role, resolved.headersInput);
    setAvailableModelsByRole(role, []);
    setModelTestStatusByRole(role, {
      status: "never_tested",
      message: "模型配置已恢复，请重新获取模型名称",
      testedAt: null,
      latencyMs: null,
      responseExcerpt: "",
    });
  };

  const handleSaveDatabaseConfig = useCallback(async (options?: { silent?: boolean }) => {
    const username = (currentUser || "default").trim() || "default";
    const normalizedType = normalizeDbTypeForRequest(dbType);
    const normalizedConfig = {
      host: (dbConfig.host || "").trim() || "localhost",
      port: (dbConfig.port || "").trim() || getDefaultPortForDbType(normalizedType),
      user: dbConfig.use_env_credentials ? "" : (dbConfig.user || "").trim(),
      password: dbConfig.use_env_credentials ? "" : dbConfig.password || "",
      database: (dbConfig.database || "").trim(),
      properties: (dbConfig.properties || "").trim(),
      region: (dbConfig.region || "").trim(),
      use_env_credentials: Boolean(dbConfig.use_env_credentials),
      tunnel_endpoint: (dbConfig.tunnel_endpoint || "").trim(),
      logview_host: (dbConfig.logview_host || "").trim(),
      quota_name: (dbConfig.quota_name || "").trim(),
      endpoint_mode: (dbConfig.endpoint_mode || "").trim(),
      schema: (dbConfig.schema || "").trim(),
    };
    const connectionId = buildDatabaseConnectionId(
      normalizedType,
      normalizedConfig as unknown as Record<string, unknown>
    );
    const snapshot = { dbType: normalizedType, dbConfig: normalizedConfig };

    if (typeof window !== "undefined") {
      localStorage.setItem(
        getUserDbSettingsStorageKey(username),
        JSON.stringify(snapshot)
      );
      // 兼容历史版本默认用户缓存，避免升级后丢失旧配置
      if (username === "default") {
        localStorage.setItem(LEGACY_DB_SETTINGS_STORE_KEY, JSON.stringify(snapshot));
      }
    }

    try {
      await fetch(
        `${API_URLS.CONFIG_DATABASES_SAVE}?username=${username}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username,
            connection: {
              id: connectionId,
              dbType: normalizedType,
              config: normalizedConfig,
              label:
                normalizedType === "sqlite"
                  ? `${normalizedType}@${normalizedConfig.database}`
                  : `${normalizedType}@${normalizedConfig.user || "anonymous"}@${normalizedConfig.host || "localhost"}:${normalizedConfig.port || getDefaultPortForDbType(normalizedType)}/${normalizedConfig.database}`,
            },
          }),
        }
      );

      const normalizedSaved = normalizeSavedDbConnections([
        {
          id: connectionId,
          dbType: normalizedType,
          config: normalizedConfig,
        },
      ]);
      const savedItem = normalizedSaved[0];
      if (savedItem) {
        setSavedDbConnections((prev) => {
          const existing = prev.filter((item) => item.id !== savedItem.id);
          return [...existing, savedItem];
        });
        setSelectedDbSourceIds((prev) => {
          if (prev.includes(savedItem.id)) {
            return prev;
          }
          return [...prev, savedItem.id];
        });
        setDataSourceSelection((prev) => {
          if (prev.selectedDbSourceIds.includes(savedItem.id)) {
            return prev;
          }
          return {
            ...prev,
            selectedDbSourceIds: [...prev.selectedDbSourceIds, savedItem.id],
          };
        });
        setSourceSelectionExplicit(true);
      }

      if (!options?.silent) {
        toast({ description: "数据库配置已保存到本地" });
      }
    } catch {
      if (!options?.silent) {
        toast({ description: "数据库配置已保存到当前浏览器" });
      }
    }
  }, [currentUser, dbConfig, dbType, toast]);

  const prevDbTestedRef = useRef(false);
  useEffect(() => {
    if (isDbTested && !prevDbTestedRef.current) {
      void handleSaveDatabaseConfig({ silent: true });
    }
    prevDbTestedRef.current = isDbTested;
  }, [isDbTested, handleSaveDatabaseConfig]);

  const handleApplySavedDbConnection = useCallback((connectionId: string) => {
    const target = savedDbConnections.find((item) => item.id === connectionId);
    if (!target) {
      return;
    }

    handleDbTypeChange(target.dbType);
    setDbConfig((prev) => ({
      ...prev,
      host: target.config.host || "localhost",
      port: target.config.port || getDefaultPortForDbType(target.dbType),
      user: target.config.user || "",
      password: target.config.password || "",
      database: target.config.database || "",
      properties: target.config.properties || "",
      region: target.config.region || "",
      use_env_credentials: Boolean(target.config.use_env_credentials),
      tunnel_endpoint: target.config.tunnel_endpoint || "",
      logview_host: target.config.logview_host || "",
      quota_name: target.config.quota_name || "",
      endpoint_mode: target.config.endpoint_mode || "",
      schema: target.config.schema || "",
    }));

    setSelectedDbSourceIds((prev) => {
      if (prev.includes(connectionId)) {
        return prev;
      }
      return [...prev, connectionId];
    });

    setDataSourceSelection((prev) => {
      if (prev.selectedDbSourceIds.includes(connectionId)) {
        return prev;
      }
      return {
        ...prev,
        selectedDbSourceIds: [...prev.selectedDbSourceIds, connectionId],
      };
    });

    setSourceSelectionExplicit(true);
    toast({ description: `已切换到连接: ${target.label}` });
  }, [savedDbConnections, handleDbTypeChange, setDbConfig, toast]);

  const handleToggleSavedDbSourceSelection = useCallback((connectionId: string, checked: boolean) => {
    setSelectedDbSourceIds((prev) => {
      const idSet = new Set(prev);
      if (checked) {
        idSet.add(connectionId);
      } else {
        idSet.delete(connectionId);
      }
      return Array.from(idSet);
    });

    setDataSourceSelection((prev) => {
      const idSet = new Set(prev.selectedDbSourceIds);
      if (checked) {
        idSet.add(connectionId);
      } else {
        idSet.delete(connectionId);
      }
      return {
        ...prev,
        selectedDbSourceIds: Array.from(idSet),
      };
    });

    setSourceSelectionExplicit(true);
  }, []);

  const handleDeleteSavedDbConnection = useCallback(async (connectionId: string) => {
    const username = (currentUser || "default").trim() || "default";
    const target = savedDbConnections.find((item) => item.id === connectionId);

    if (!target) {
      return;
    }

    setDeletingDbConnectionId(connectionId);
    try {
      const response = await fetch(API_URLS.CONFIG_DATABASES_DELETE, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, id: connectionId }),
      });

      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.message || "删除连接失败");
      }

      setSavedDbConnections((prev) => prev.filter((item) => item.id !== connectionId));
      setSelectedDbSourceIds((prev) => prev.filter((id) => id !== connectionId));
      setDataSourceSelection((prev) => ({
        ...prev,
        selectedDbSourceIds: prev.selectedDbSourceIds.filter((id) => id !== connectionId),
      }));

      toast({ description: `已删除连接: ${target.label}` });
    } catch (error) {
      const message = error instanceof Error ? error.message : "删除连接失败";
      toast({ description: message, variant: "destructive" });
    } finally {
      setDeletingDbConnectionId(null);
    }
  }, [currentUser, savedDbConnections, toast]);

  const handleGenerateDataProfileReport = useCallback(async () => {
    if (isGeneratingDataProfileReport) {
      return;
    }

    const allowDatabaseSources = Boolean(isDbReady);
    const selectedIdSet = allowDatabaseSources ? new Set(effectiveSelectedDbSourceIds) : new Set<string>();
    const databaseSourcesForReport = allowDatabaseSources
      ? savedDbConnections
          .filter((connection) => selectedIdSet.has(connection.id))
          .map((connection) => ({
            id: connection.id,
            label: connection.label,
            dbType: connection.dbType,
            config: connection.config,
          }))
      : [];

    let fallbackPayload: ReturnType<typeof buildDbRequestPayload> | null = null;
    if (!databaseSourcesForReport.length && allowDatabaseSources && dbConfig.database?.trim()) {
      fallbackPayload = buildDbRequestPayload();
    }

    if (!hasKnowledgeSeed) {
      toast({ description: "请先上传数据文件，再生成上传数据语义上下文", variant: "destructive" });
      return;
    }

    setIsGeneratingDataProfileReport(true);
    try {
      const response = await fetch(API_URLS.DATA_PROFILE_REPORT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          username: currentUser || "default",
          selected_database_sources: databaseSourcesForReport,
          db_type: fallbackPayload?.db_type,
          config: fallbackPayload?.config,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.message || payload?.detail || "数据探查报告生成失败");
      }

      await refreshWorkspace();
      if (payload?.skipped && payload?.filename) {
        toast({ description: `已刷新上传数据语义上下文：${payload.filename}` });
        return;
      }
      toast({ description: payload.summary || payload.message || "上传数据语义上下文已生成" });
    } catch (error) {
      const message = error instanceof Error ? error.message : "上传数据语义上下文生成失败";
      toast({ description: message, variant: "destructive" });
    } finally {
      setIsGeneratingDataProfileReport(false);
    }
  }, [
    buildDbRequestPayload,
    currentUser,
    dbConfig.database,
    effectiveSelectedDbSourceIds,
    isGeneratingDataProfileReport,
    refreshWorkspace,
    savedDbConnections,
    sessionId,
    toast,
    hasKnowledgeSeed,
    isDbReady,
  ]);

  const getAnalysisHistoryAuthHeaders = useCallback((): Record<string, string> => {
    const authToken = getStoredAuthToken();
    return authToken ? { Authorization: `Bearer ${authToken}` } : {};
  }, []);

  const loadAnalysisHistoryDetail = useCallback(async (runId: string, options?: { silent?: boolean; ownerUsername?: string }) => {
    if (!runId) {
      setSelectedAnalysisHistoryRun(null);
      setAnalysisHistoryEvents([]);
      return;
    }
    const authHeaders = getAnalysisHistoryAuthHeaders();
    if (!authHeaders.Authorization) {
      setSelectedAnalysisHistoryRun(null);
      setAnalysisHistoryEvents([]);
      return;
    }
    setIsLoadingAnalysisHistoryDetail(true);
    try {
      const username = encodeURIComponent((options?.ownerUsername || currentUser || "default").trim() || "default");
      const response = await fetch(
        `${API_URLS.ANALYSIS_HISTORY_LIST}/${encodeURIComponent(runId)}?username=${username}`,
        { headers: authHeaders },
      );
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "分析历史详情加载失败");
      }
      setSelectedAnalysisHistoryRun(payload.run || null);
      setAnalysisHistoryEvents(Array.isArray(payload.events) ? payload.events : []);
    } catch (error) {
      if (!options?.silent) {
        const message = error instanceof Error ? error.message : "分析历史详情加载失败";
        toast({ description: message, variant: "destructive" });
      }
    } finally {
      setIsLoadingAnalysisHistoryDetail(false);
    }
  }, [currentUser, getAnalysisHistoryAuthHeaders, toast]);

  const loadAnalysisHistory = useCallback(async (options?: { preferredRunId?: string; silent?: boolean }) => {
    const authHeaders = getAnalysisHistoryAuthHeaders();
    if (!authHeaders.Authorization) {
      setAnalysisHistoryRuns([]);
      setAnalysisHistoryEvents([]);
      setSelectedAnalysisHistoryRun(null);
      setAnalysisHistoryStats({ total: 0, completed: 0, failed: 0, warning: 0 });
      return;
    }
    setIsLoadingAnalysisHistory(true);
    try {
      const username = encodeURIComponent((currentUser || "default").trim() || "default");
      const response = await fetch(
        `${API_URLS.ANALYSIS_HISTORY_LIST}?username=${username}&limit=40`,
        { headers: authHeaders },
      );
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "分析历史加载失败");
      }

      setAnalysisHistorySettings({
        ...DEFAULT_ANALYSIS_HISTORY_SETTINGS,
        ...(payload.settings || {}),
      });
      const runs: AnalysisHistoryRunSummary[] = Array.isArray(payload.runs) ? payload.runs : [];
      setAnalysisHistoryRuns(runs);
      setAnalysisHistoryStats({
        total: Number(payload.stats?.total || 0),
        completed: Number(payload.stats?.completed || 0),
        failed: Number(payload.stats?.failed || 0),
        warning: Number(payload.stats?.warning || 0),
      });

      const preferredRunId =
        options?.preferredRunId ||
        selectedAnalysisHistoryRun?.run_id ||
        (runs[0]?.run_id as string | undefined) ||
        "";

      const preferredRun = runs.find((item) => item?.run_id === preferredRunId) || runs[0] || null;

      if (preferredRun?.run_id) {
        await loadAnalysisHistoryDetail(preferredRun.run_id, {
          silent: true,
          ownerUsername: String(preferredRun.username || "").trim(),
        });
      } else {
        setSelectedAnalysisHistoryRun(null);
        setAnalysisHistoryEvents([]);
      }
    } catch (error) {
      if (!options?.silent) {
        const message = error instanceof Error ? error.message : "分析历史加载失败";
        toast({ description: message, variant: "destructive" });
      }
    } finally {
      setIsLoadingAnalysisHistory(false);
    }
  }, [currentUser, getAnalysisHistoryAuthHeaders, loadAnalysisHistoryDetail, selectedAnalysisHistoryRun?.run_id, toast]);

  const handleSelectAnalysisHistoryRun = useCallback((runId: string) => {
    const existingRun = analysisHistoryRuns.find((item) => item.run_id === runId) || null;
    if (existingRun) {
      setSelectedAnalysisHistoryRun(existingRun);
    }
    void loadAnalysisHistoryDetail(runId, { ownerUsername: String(existingRun?.username || "").trim() });
  }, [analysisHistoryRuns, loadAnalysisHistoryDetail]);

  const handleSaveAnalysisHistorySettings = useCallback(async () => {
    setIsSavingAnalysisHistorySettings(true);
    try {
      const authHeaders = getAnalysisHistoryAuthHeaders();
      const response = await fetch(API_URLS.CONFIG_ANALYSIS_HISTORY_SAVE, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({
          username: currentUser || "default",
          settings: analysisHistorySettings,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "分析历史配置保存失败");
      }
      setAnalysisHistorySettings({
        ...DEFAULT_ANALYSIS_HISTORY_SETTINGS,
        ...(payload.settings || {}),
      });
      toast({ description: payload.message || "分析历史配置已保存" });
      await loadAnalysisHistory({ preferredRunId: selectedAnalysisHistoryRun?.run_id, silent: true });
    } catch (error) {
      const message = error instanceof Error ? error.message : "分析历史配置保存失败";
      toast({ description: message, variant: "destructive" });
    } finally {
      setIsSavingAnalysisHistorySettings(false);
    }
  }, [analysisHistorySettings, currentUser, getAnalysisHistoryAuthHeaders, loadAnalysisHistory, selectedAnalysisHistoryRun?.run_id, toast]);

  const handleDeleteAnalysisHistorySessions = useCallback(async (sessionIds: string[]) => {
    const normalizedSessionIds = Array.from(new Set(sessionIds.map((item) => String(item || "").trim()).filter(Boolean)));
    if (normalizedSessionIds.length === 0) {
      return;
    }

    setIsDeletingAnalysisHistory(true);
    try {
      const authHeaders = getAnalysisHistoryAuthHeaders();
      const response = await fetch(API_URLS.ANALYSIS_HISTORY_DELETE, {
        method: "DELETE",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({
          username: currentUser || "default",
          session_ids: normalizedSessionIds,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "分析历史删除失败");
      }

      const deletedSessionIds = new Set(normalizedSessionIds);
      const preferredRunId = analysisHistoryRuns.find((item) => !deletedSessionIds.has(item.session_id || item.run_id))?.run_id;
      if (runtimeAnalysisRun?.session_id && deletedSessionIds.has(runtimeAnalysisRun.session_id)) {
        setRuntimeAnalysisRun(null);
        setRuntimeAnalysisEvents([]);
      }
      toast({ description: payload.message || `已删除 ${normalizedSessionIds.length} 个 session` });
      await loadAnalysisHistory({ preferredRunId, silent: true });
    } catch (error) {
      const message = error instanceof Error ? error.message : "分析历史删除失败";
      toast({ description: message, variant: "destructive" });
    } finally {
      setIsDeletingAnalysisHistory(false);
    }
  }, [analysisHistoryRuns, currentUser, getAnalysisHistoryAuthHeaders, loadAnalysisHistory, runtimeAnalysisRun?.session_id, toast]);

  useEffect(() => {
    if (showSystemSettings && systemSettingsTab === "history") {
      void loadAnalysisHistory({ silent: true });
    }
  }, [showSystemSettings, systemSettingsTab, loadAnalysisHistory]);

  const normalizeMarketplaceCatalog = useCallback((payload: any): MarketplaceCatalog => {
    const tools = Array.isArray(payload?.tools) ? payload.tools as MarketplaceItem[] : [];
    const skills = Array.isArray(payload?.skills) ? payload.skills as MarketplaceItem[] : [];
    const installed = Array.isArray(payload?.installed) ? payload.installed as MarketplaceItem[] : [];
    const installedGroups = Array.isArray(payload?.installed_groups) ? payload.installed_groups : [];
    return {
      tools,
      skills,
      installed,
      installed_groups: installedGroups,
      categories: {
        tool: Array.isArray(payload?.categories?.tool) ? payload.categories.tool : [],
        skill: Array.isArray(payload?.categories?.skill) ? payload.categories.skill : [],
      },
      summary: {
        tool_count: Number(payload?.summary?.tool_count || tools.length || 0),
        skill_count: Number(payload?.summary?.skill_count || skills.length || 0),
        installed_count: Number(payload?.summary?.installed_count || installed.length || 0),
        enabled_count: Number(payload?.summary?.enabled_count || installed.filter((item) => item.enabled).length || 0),
        ready_count: Number(payload?.summary?.ready_count || installed.filter((item) => item.integration_status === "ready").length || 0),
        partial_count: Number(payload?.summary?.partial_count || installed.filter((item) => item.integration_status === "partial").length || 0),
      },
    };
  }, []);

  const loadMarketplaceCatalog = useCallback(async (options?: { silent?: boolean }) => {
    setIsLoadingMarketplace(true);
    try {
      const username = encodeURIComponent((currentUser || "default").trim() || "default");
      const response = await fetch(`${API_URLS.CONFIG_MARKETPLACE_GET}?username=${username}`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "工具与技能市场加载失败");
      }
      setMarketplaceCatalog(normalizeMarketplaceCatalog(payload));
    } catch (error) {
      if (!options?.silent) {
        const message = error instanceof Error ? error.message : "工具与技能市场加载失败";
        toast({ description: message, variant: "destructive" });
      }
    } finally {
      setIsLoadingMarketplace(false);
    }
  }, [currentUser, normalizeMarketplaceCatalog, toast]);

  const handleMarketplaceMutation = useCallback(async (
    endpoint: string,
    init: RequestInit,
    errorMessage: string,
  ) => {
    setIsMarketplaceActionPending(true);
    try {
      const response = await fetch(endpoint, init);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        const detail = payload?.detail;
        if (typeof detail === "string" && detail.trim()) {
          throw new Error(detail.trim());
        }
        if (detail && typeof detail === "object") {
          const detailMessage = typeof detail.message === "string" && detail.message.trim()
            ? detail.message.trim()
            : (typeof payload?.message === "string" ? payload.message : "").trim();
          const fieldErrors = Array.isArray(detail.field_errors) ? detail.field_errors : [];
          const firstFieldError = fieldErrors.find((item: any) => item && typeof item === "object");
          if (firstFieldError) {
            const field = String(firstFieldError.field || "字段").trim() || "字段";
            const message = String(firstFieldError.message || "配置校验失败").trim() || "配置校验失败";
            throw new Error(`${detailMessage || errorMessage}（${field}: ${message}）`);
          }
          throw new Error(detailMessage || errorMessage);
        }
        throw new Error(payload?.message || errorMessage);
      }
      if (payload?.catalog) {
        setMarketplaceCatalog(normalizeMarketplaceCatalog(payload.catalog));
      } else {
        await loadMarketplaceCatalog({ silent: true });
      }
      toast({ description: payload?.message || "工具与技能市场已更新" });
    } catch (error) {
      const message = error instanceof Error ? error.message : errorMessage;
      toast({ description: message, variant: "destructive" });
    } finally {
      setIsMarketplaceActionPending(false);
    }
  }, [loadMarketplaceCatalog, normalizeMarketplaceCatalog, toast]);

  const handleInstallMarketplaceItem = useCallback((itemType: MarketplaceItemType, itemId: string, options?: MarketplaceInstallOptions) => {
    void handleMarketplaceMutation(
      API_URLS.CONFIG_MARKETPLACE_INSTALL,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: currentUser || "default",
          item_type: itemType,
          item_id: itemId,
          config: options?.config || {},
          permission_scopes: options?.permission_scopes || {},
          approve_high_risk_permissions: Boolean(options?.approve_high_risk_permissions),
          trace_id: options?.trace_id || "",
          notes: options?.notes || "",
        }),
      },
      "安装市场条目失败",
    );
  }, [currentUser, handleMarketplaceMutation]);

  const handleUpdateMarketplaceItemStatus = useCallback((itemType: MarketplaceItemType, itemId: string, status: "installed" | "disabled") => {
    void handleMarketplaceMutation(
      API_URLS.CONFIG_MARKETPLACE_STATUS,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: currentUser || "default", item_type: itemType, item_id: itemId, status }),
      },
      "更新市场条目状态失败",
    );
  }, [currentUser, handleMarketplaceMutation]);

  const handleUninstallMarketplaceItem = useCallback((itemType: MarketplaceItemType, itemId: string) => {
    void handleMarketplaceMutation(
      API_URLS.CONFIG_MARKETPLACE_INSTALL,
      {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: currentUser || "default", item_type: itemType, item_id: itemId }),
      },
      "卸载市场条目失败",
    );
  }, [currentUser, handleMarketplaceMutation]);

  const handleRegisterMarketplaceSkill = useCallback((draft: MarketplaceSkillDraft) => {
    void handleMarketplaceMutation(
      API_URLS.CONFIG_MARKETPLACE_SKILL_REGISTER,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: currentUser || "default", skill: draft }),
      },
      "登记技能失败",
    );
  }, [currentUser, handleMarketplaceMutation]);

  const loadDataDictionary = useCallback(async (options?: { silent?: boolean }) => {
    setIsLoadingDataDictionary(true);
    try {
      const username = encodeURIComponent((currentUser || "default").trim() || "default");
      const response = await fetch(`${API_URLS.CONFIG_DATA_DICTIONARY_GET}?username=${username}&limit=800`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "数据字典加载失败");
      }

      const entries = Array.isArray(payload.entries) ? payload.entries : [];
      setDataDictionaryEntries(entries);
      setDataDictionaryTotal(Number(payload.total || entries.length || 0));
    } catch (error) {
      if (!options?.silent) {
        const message = error instanceof Error ? error.message : "数据字典加载失败";
        toast({ description: message, variant: "destructive" });
      }
    } finally {
      setIsLoadingDataDictionary(false);
    }
  }, [currentUser, toast]);

  const handleDeleteDataDictionaryEntries = useCallback(async (ids: string[]) => {
    if (!ids.length) {
      return;
    }

    setIsDeletingDataDictionary(true);
    try {
      const response = await fetch(API_URLS.CONFIG_DATA_DICTIONARY_DELETE, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: currentUser || "default",
          ids,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "撤销数据字典失败");
      }

      toast({ description: payload.message || `已撤销 ${ids.length} 条数据字典记录` });
      await loadDataDictionary({ silent: true });
    } catch (error) {
      const message = error instanceof Error ? error.message : "撤销数据字典失败";
      toast({ description: message, variant: "destructive" });
    } finally {
      setIsDeletingDataDictionary(false);
    }
  }, [currentUser, loadDataDictionary, toast]);

  const handleImportDataDictionaryFile = useCallback(async (file: File) => {
    setIsImportingDataDictionary(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("username", currentUser || "default");
      formData.append("session_id", sessionId);

      const selectedIdSet = new Set(effectiveSelectedDbSourceIds);
      const selectedSources = savedDbConnections.filter((item) => selectedIdSet.has(item.id));
      if (selectedSources.length === 1) {
        formData.append("default_source_label", selectedSources[0].label);
      }

      const response = await fetch(API_URLS.CONFIG_DATA_DICTIONARY_IMPORT, {
        method: "POST",
        body: formData,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "数据字典导入失败");
      }

      await loadDataDictionary({ silent: true });
      const addedCount = Number(payload?.result?.added_count || 0);
      const updatedCount = Number(payload?.result?.updated_count || 0);
      const importedCount = Number(payload?.import_meta?.imported_count || addedCount + updatedCount || 0);
      toast({ description: payload?.message || `已导入 ${importedCount} 条数据字典理解（新增 ${addedCount}，更新 ${updatedCount}）` });
    } catch (error) {
      const message = error instanceof Error ? error.message : "数据字典导入失败";
      toast({ description: message, variant: "destructive" });
      throw error;
    } finally {
      setIsImportingDataDictionary(false);
    }
  }, [currentUser, effectiveSelectedDbSourceIds, loadDataDictionary, savedDbConnections, sessionId, toast]);

  const persistAiDataDictionaryEntries = useCallback(async (
    rawItems: Array<{
      id: string;
      source_label?: string;
      table?: string;
      field?: string;
      proposed_meaning?: string;
      question?: string;
      confidence?: string;
      analysis_usage?: string;
    }>,
    options?: { silent?: boolean },
  ) => {
    const normalizedItems = rawItems
      .map((item) => ({
        id: String(item.id || "").trim(),
        source_label: String(item.source_label || "").trim(),
        table: String(item.table || "").trim(),
        field: String(item.field || "").trim(),
        code_explanation: "",
        ai_understanding: String(item.proposed_meaning || "").trim(),
        meaning: String(item.proposed_meaning || "").trim(),
        question: String(item.question || "").trim(),
        confidence: String(item.confidence || "").trim(),
        analysis_usage: String(item.analysis_usage || "").trim(),
      }))
      .filter((item) => item.id || item.table || item.field || item.ai_understanding);

    if (!normalizedItems.length) {
      return false;
    }

    const selectedIdSet = new Set(effectiveSelectedDbSourceIds);
    const selectedSources = savedDbConnections.filter((item) => selectedIdSet.has(item.id));

    const response = await fetch(API_URLS.CONFIG_DATA_DICTIONARY_SAVE, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: currentUser || "default",
        session_id: sessionId,
        source_labels: selectedSources.map((item) => item.label),
        dictionary: {
          items: normalizedItems,
        },
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload?.success) {
      throw new Error(payload?.detail || payload?.message || "保存 AI 数据字典理解失败");
    }

    await loadDataDictionary({ silent: true });
    if (!options?.silent) {
      toast({ description: `已将 ${normalizedItems.length} 条 AI 数据字典理解写入设置 → 数据字典` });
    }
    return true;
  }, [currentUser, effectiveSelectedDbSourceIds, loadDataDictionary, savedDbConnections, sessionId, toast]);

  const handleSaveDataDictionaryEntry = useCallback(async (entryId: string, aiUnderstanding: string) => {
    const targetEntry = dataDictionaryEntries.find((item) => item.id === entryId);
    if (!targetEntry) {
      throw new Error("未找到要保存的数据字典条目");
    }

    const response = await fetch(API_URLS.CONFIG_DATA_DICTIONARY_SAVE, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: currentUser || "default",
        session_id: sessionId,
        source_labels: targetEntry.source_label ? [targetEntry.source_label] : [],
        dictionary: {
          items: [
            {
              id: targetEntry.id,
              source_label: targetEntry.source_label,
              table: targetEntry.table,
              field: targetEntry.field,
              code_explanation: targetEntry.code_explanation,
              ai_understanding: aiUnderstanding,
              meaning: aiUnderstanding,
              question: targetEntry.question,
              confidence: targetEntry.confidence,
              analysis_usage: targetEntry.analysis_usage,
            },
          ],
        },
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload?.success) {
      throw new Error(payload?.detail || payload?.message || "保存 AI 数据字典理解失败");
    }

    await loadDataDictionary({ silent: true });
    toast({ description: "AI 关联理解的数据定义已保存到知识库" });
  }, [currentUser, dataDictionaryEntries, loadDataDictionary, sessionId, toast]);

  useEffect(() => {
    if (showSystemSettings && systemSettingsTab === "dictionary") {
      void loadDataDictionary({ silent: true });
    }
  }, [showSystemSettings, systemSettingsTab, loadDataDictionary]);

  useEffect(() => {
    if (showSystemSettings && systemSettingsTab === "marketplace") {
      void loadMarketplaceCatalog({ silent: true });
    }
  }, [showSystemSettings, systemSettingsTab, loadMarketplaceCatalog]);

  const loadRuntimeAnalysisTrace = useCallback(async (options?: { silent?: boolean }) => {
    const scope = `${currentUser || ""}:${sessionId}`;
    if (analysisScopeRef.current !== scope) return;
    const epoch = analysisEpochRef.current;
    const pending = runtimeTraceInFlightRef.current;
    if (pending?.scope === scope && pending.epoch === epoch) return;
    const poll = ++runtimeTracePollRef.current;
    const isCurrent = () => analysisScopeRef.current === scope && isCurrentAnalysisCallback(epoch, analysisEpochRef.current, poll, runtimeTracePollRef.current);
    if (!currentUser) {
      setRuntimeAnalysisRun(null);
      setRuntimeAnalysisEvents([]);
      return;
    }

    const authHeaders = getAnalysisHistoryAuthHeaders();
    if (!authHeaders.Authorization) {
      setRuntimeAnalysisRun(null);
      setRuntimeAnalysisEvents([]);
      return;
    }

    runtimeTraceInFlightRef.current = { scope, epoch, poll };
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    setIsLoadingRuntimeAnalysisTrace(true);
    try {
      const username = encodeURIComponent((currentUser || "default").trim() || "default");
      const response = await fetch(`${API_URLS.ANALYSIS_HISTORY_LIST}?username=${username}&limit=20`, {
        headers: authHeaders,
        signal: controller.signal,
      });
      const payload = await response.json().catch(() => ({}));
      if (!isCurrent()) return;
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "运行态分析历史加载失败");
      }

      const runs = Array.isArray(payload.runs) ? payload.runs : [];
      const excludeRunId = runtimeTraceExcludeRunIdRef.current;
      const excludedIndex = runs.findIndex((item: AnalysisHistoryRunSummary) => item.run_id === excludeRunId);
      const eligibleRuns = excludedIndex >= 0 ? runs.slice(0, excludedIndex) : runs;
      const latestRunForSession = eligibleRuns.find((item: AnalysisHistoryRunSummary) => {
        if (item.session_id !== sessionId) return false;
        if (excludeRunId && item.run_id === excludeRunId) return false;
        return true;
      }) || null;
      if (!latestRunForSession) {
        setRuntimeAnalysisRun(null);
        setRuntimeAnalysisEvents([]);
        return;
      }

      const unchanged =
        runtimeAnalysisRun?.run_id === latestRunForSession.run_id &&
        runtimeAnalysisRun?.event_count === latestRunForSession.event_count &&
        runtimeAnalysisRun?.status === latestRunForSession.status &&
        runtimeAnalysisRun?.updated_at === latestRunForSession.updated_at &&
        runtimeAnalysisEvents.length > 0;

      if (unchanged) {
        return;
      }

      const detailResponse = await fetch(`${API_URLS.ANALYSIS_HISTORY_LIST}/${encodeURIComponent(latestRunForSession.run_id)}?username=${username}`, {
        headers: authHeaders,
        signal: controller.signal,
      });
      const detailPayload = await detailResponse.json().catch(() => ({}));
      if (!isCurrent()) return;
      if (!detailResponse.ok || !detailPayload?.success) {
        throw new Error(detailPayload?.detail || detailPayload?.message || "运行态分析详情加载失败");
      }

      setRuntimeAnalysisRun(detailPayload.run || latestRunForSession);
      setRuntimeAnalysisEvents(Array.isArray(detailPayload.events) ? detailPayload.events : []);
    } catch (error) {
      if (isCurrent() && !options?.silent) {
        const message = error instanceof Error ? error.message : "运行态分析历史加载失败";
        toast({ description: message, variant: "destructive" });
      }
    } finally {
      window.clearTimeout(timeout);
      if (runtimeTraceInFlightRef.current?.poll === poll) runtimeTraceInFlightRef.current = null;
      if (isCurrent()) setIsLoadingRuntimeAnalysisTrace(false);
    }
  }, [currentUser, getAnalysisHistoryAuthHeaders, runtimeAnalysisEvents.length, runtimeAnalysisRun?.event_count, runtimeAnalysisRun?.run_id, runtimeAnalysisRun?.status, runtimeAnalysisRun?.updated_at, sessionId, toast]);

  const submitPasswordChange = useCallback(async () => {
    if (!currentUser) {
      toast({ description: "请先登录后再修改密码", variant: "destructive" });
      return;
    }
    if (!newPasswordInput || newPasswordInput.length < 8) {
      toast({ description: "新密码至少需要 8 位", variant: "destructive" });
      return;
    }
    if (newPasswordInput !== confirmPasswordInput) {
      toast({ description: "两次输入的新密码不一致", variant: "destructive" });
      return;
    }
    if (isChangingPassword) return;

    setIsChangingPassword(true);
    try {
      const response = await fetch(API_URLS.AUTH_CHANGE_PASSWORD, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: currentUser,
          old_password: currentPasswordInput,
          new_password: newPasswordInput,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload?.detail || payload?.message || "修改密码失败");
      }

      setAuthPassword(newPasswordInput);
      setCurrentPasswordInput("");
      setNewPasswordInput("");
      setConfirmPasswordInput("");
      setShowChangePasswordDialog(false);
      toast({ description: "密码已更新" });
    } catch (error) {
      const message = error instanceof Error ? error.message : "修改密码失败";
      toast({ description: message, variant: "destructive" });
    } finally {
      setIsChangingPassword(false);
    }
  }, [
    confirmPasswordInput,
    currentPasswordInput,
    currentUser,
    isChangingPassword,
    newPasswordInput,
    setAuthPassword,
    toast,
  ]);

  const [isAnalyzing, setIsAnalyzing] = useState(false); // 是否正在分析中
  useEffect(() => {
    if (!isTyping && !isAnalyzing && runtimeAnalysisRun?.status !== "running" && isLoggedIn) {
      userWorkspace.syncArtifacts(workspaceArtifacts(workspaceTree as WorkspaceNode | null, currentUser || "", sessionId));
    }
  }, [workspaceTree, isTyping, isAnalyzing, runtimeAnalysisRun?.status, isLoggedIn, currentUser, sessionId, userWorkspace.syncArtifacts]);

  useEffect(() => {
    const shouldPollRuntimeTrace = isAnalyzing || runtimeAnalysisRun?.status === "running";
    if (!shouldPollRuntimeTrace) {
      return;
    }

    void loadRuntimeAnalysisTrace({ silent: true });
    const timer = window.setInterval(() => {
      void loadRuntimeAnalysisTrace({ silent: true });
    }, 400);
    return () => window.clearInterval(timer);
  }, [isAnalyzing, loadRuntimeAnalysisTrace, runtimeAnalysisRun?.status]);

  useEffect(() => {
    if (!sessionId || !currentUser) {
      return;
    }
    if (isAnalyzing || runtimeAnalysisRun?.status === "running") {
      return;
    }
    const timer = window.setInterval(() => {
      void loadRuntimeAnalysisTrace({ silent: true });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [currentUser, isAnalyzing, loadRuntimeAnalysisTrace, runtimeAnalysisRun?.status, sessionId]);

  useEffect(() => {
    setAnalysisHistoryRuns([]);
    setAnalysisHistoryEvents([]);
    setSelectedAnalysisHistoryRun(null);
    setAnalysisHistoryStats({ total: 0, completed: 0, failed: 0, warning: 0 });
    setAnalysisHistorySettings({ ...DEFAULT_ANALYSIS_HISTORY_SETTINGS });
    setDataDictionaryEntries([]);
    setDataDictionaryTotal(0);
    setMarketplaceCatalog(null);
    setRuntimeAnalysisRun(null);
    setRuntimeAnalysisEvents([]);
  }, [currentUser]);

  useEffect(() => {
    setRuntimeAnalysisRun(null);
    setRuntimeAnalysisEvents([]);
    setSelectedAnalysisHistoryRun(null);
    setAnalysisHistoryEvents([]);
    setHasAnalysisCompleted(false);
  }, [sessionId]);

  // 智能体介绍面板状态
  const [showAgentIntro, setShowAgentIntro] = useState(false);

  // 过程指导（Side Guidance / Side Task）状态
  const [sideGuidanceOpen, setSideGuidanceOpen] = useState(false);
  const [sideGuidanceText, setSideGuidanceText] = useState("");
  const [isSubmittingGuidance, setIsSubmittingGuidance] = useState(false);

  // 预览弹窗状态
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const [previewTitle, setPreviewTitle] = useState<string>("");
  const [previewContent, setPreviewContent] = useState<string>("");
  const [previewType, setPreviewType] = useState<
    "text" | "image" | "pdf" | "binary" | "dataset" | "office"
  >("text");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewDownloadUrl, setPreviewDownloadUrl] = useState<string>("");
  const previewScrollRef = useRef<HTMLDivElement>(null);
  const previewRequestRef = useRef(0);
  const [activeWorkspaceOutputCategory, setActiveWorkspaceOutputCategory] =
    useState<OutputCategoryId>("reports");
  const [isDownloadingOutputsZip, setIsDownloadingOutputsZip] =
    useState(false);
  const [deleteConfirmPath, setDeleteConfirmPath] = useState<string | null>(
    null
  );
  const [deleteIsDir, setDeleteIsDir] = useState<boolean>(false);
  const fileRefreshTimerRef = useRef<number | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const composerTextareaRef = useRef<HTMLTextAreaElement>(null);
  const composerResizeStateRef = useRef({
    active: false,
    startY: 0,
    startHeight: composerDefaultHeight,
  });
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [contextPos, setContextPos] = useState<{ x: number; y: number } | null>(
    null
  );
  const [contextTarget, setContextTarget] = useState<WorkspaceNode | null>(
    null
  );
  const [dropActive, setDropActive] = useState(false);
  const [uploadMsg, setUploadMsg] = useState<string>("");

  const lastScrollTimeRef = useRef(0);
  const scrollRafRef = useRef<number | null>(null);
  const stickToBottomRef = useRef(true);
  // const aiUpdateTimerRef = useRef<number | null>(null); // Removed in favor of RAF
  const aiPendingContentRef = useRef<string>("");
  const aiDisplayedContentRef = useRef<string>("");
  const streamRafRef = useRef<number | null>(null);
  const [streamingMessageId, setStreamingMessageId] = useState<string | null>(
    null
  );
  // 远端模型长时间无反馈卡住时的对话框（重试 / 取消）
  const [showStallDialog, setShowStallDialog] = useState(false);
  const pendingCaseFindingAutoSendRef = useRef<{
    sessionId: string;
    prompt: string;
    confirmedSelectedDbSourceIds: string[];
  } | null>(null);
  const appliedHaiSeeHandoffRef = useRef<string | null>(null);
  const attemptedHaiSeeAutoLoginRef = useRef<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const activeStreamReaderRef = useRef<ReadableStreamDefaultReader<Uint8Array> | null>(null);
  const exportReportBackendRef = useRef<any>(null); // Initialize as null
  const saveChatTimerRef = useRef<number | null>(null);
  // 雨途斩棘录相关ref
  const yutuPanelRef = useRef<HTMLDivElement>(null);

  // 组件挂载后从 localStorage 读取主题
  useEffect(() => {
    setMounted(true);
    if (typeof window !== "undefined") {
      // 配置 Monaco Editor
      configureMonaco();

      // 初始化或获取 sessionId
      let sid = localStorage.getItem("sessionId");
      if (!sid) {
        sid = `session_${Date.now()}_${Math.random()
          .toString(36)
          .substr(2, 9)}`;
        localStorage.setItem("sessionId", sid);
      }
      setSessionId(sid);

      const savedTheme = localStorage.getItem("theme");
      const shouldBeDark = savedTheme === "dark";
      setIsDarkMode(shouldBeDark);
      updateThemeClass(shouldBeDark);
      const savedAuto = localStorage.getItem("autoCollapseEnabled");
      if (savedAuto !== null) {
        setAutoCollapseEnabled(savedAuto !== "false");
      }
      // 加载分析模式和模型版本设置
      const savedAnalysisMode = localStorage.getItem("analysisMode");
      if (savedAnalysisMode) setAnalysisMode(savedAnalysisMode);
      const savedAnalysisLanguage = localStorage.getItem(ANALYSIS_LANGUAGE_STORE_KEY);
      if (savedAnalysisLanguage) {
        const normalizedLanguage = normalizeAnalysisLanguage(savedAnalysisLanguage);
        setAnalysisLanguage(normalizedLanguage);
        setPendingAnalysisLanguage(normalizedLanguage);
      }
      const savedModelVersion = localStorage.getItem("modelVersion");
      const resolvedModelVersion = normalizeModelVersionValue(savedModelVersion, startupMode);
      setModelVersion(resolvedModelVersion);
      if (!savedModelVersion) {
        localStorage.setItem("modelVersion", resolvedModelVersion);
      }
      // 加载七大原则设置
      const loadBoolSetting = (key: string, setter: (v: boolean) => void) => {
        const val = localStorage.getItem(key);
        if (val !== null) setter(val !== "false");
      };
      loadBoolSetting("selfCorrectionEnabled", setSelfCorrectionEnabled);
      loadBoolSetting("shortTestEnabled", setShortTestEnabled);
      loadBoolSetting("taskDecompositionEnabled", setTaskDecompositionEnabled);
      loadBoolSetting("explainabilityEnabled", setExplainabilityEnabled);
      loadBoolSetting("efficientProcessingEnabled", setEfficientProcessingEnabled);
      loadBoolSetting("deadLoopDetectionEnabled", setDeadLoopDetectionEnabled);
    }
  }, []);

  useEffect(() => {
    manualStepNavigationRef.current = false;
    analysisEpochRef.current += 1;
    void activeStreamReaderRef.current?.cancel().catch(() => undefined);
    try {
      abortControllerRef.current?.abort();
    } catch {
      // Browser fetch cancellation can surface as AbortError in dev overlays.
    }
    activeStreamReaderRef.current = null;
    abortControllerRef.current = null;
    setShowStallDialog(false);
    setIsTyping(false);
    setIsAnalyzing(false);
    setStreamingMessageId(null);
    setRuntimeAnalysisRun(null);
    setRuntimeAnalysisEvents([]);
    setIsLoadingRuntimeAnalysisTrace(false);
  }, [sessionId, currentUser]);

  // 按 session 维度持久化/恢复 折叠状态 与 手动锁
  useEffect(() => {
    if (!sessionId) return;
    try {
      const cs = localStorage.getItem(`collapsedSections:${sessionId}`);
      if (cs) setCollapsedSections(JSON.parse(cs));
      const ml = localStorage.getItem(`manualLocks:${sessionId}`);
      if (ml) setManualLocks(JSON.parse(ml));
    } catch { }
  }, [sessionId]);

  useEffect(() => {
    if (!sessionId) return;
    try {
      localStorage.setItem(
        `collapsedSections:${sessionId}`,
        JSON.stringify(collapsedSections)
      );
      localStorage.setItem(
        `manualLocks:${sessionId}`,
        JSON.stringify(manualLocks)
      );
    } catch { }
  }, [sessionId, collapsedSections, manualLocks]);

  // 当 activeSection 变化时自动滚动到对应步骤
  useEffect(() => {
    if (!manualStepNavigationRef.current && activeSection && stepNavigatorRef.current) {
      const activeStepElement = activeStepRefs.current.get(activeSection);
      if (activeStepElement) {
        const container = stepNavigatorRef.current;
        const stepRect = activeStepElement.getBoundingClientRect();
        const containerRect = container.getBoundingClientRect();

        const scrollLeft =
          activeStepElement.offsetLeft -
          containerRect.width / 2 +
          stepRect.width / 2;

        container.scrollTo({
          left: scrollLeft,
          behavior: "smooth",
        });
      }
    }
  }, [activeSection]);

  // --- 雨途斩棘录函数 ---
  const [showBackupRestore, setShowBackupRestore] = useState(false);
  const [backups, setBackups] = useState<string[]>([]);
  const [selectedBackup, setSelectedBackup] = useState<string>("");
  const [restoreMode, setRestoreMode] = useState<"append" | "overwrite">("append");
  const [backupName, setBackupName] = useState<string>("");
  const [isCreatingBackup, setIsCreatingBackup] = useState(false);

  const createBackup = async () => {
    try {
      setIsCreatingBackup(true);
      const res = await fetch(`${API_URLS.YUTU_BACKUP_CREATE}?username=${encodeURIComponent(currentUser || "")}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: backupName })
      });
      if (res.ok) {
        toast({ description: "备份创建成功" });
        setBackupName("");
        loadBackups();
      }
    } catch (e) {
      toast({ description: "备份失败", variant: "destructive" });
    } finally {
      setIsCreatingBackup(false);
    }
  };

  const deleteBackupFile = async (filename: string) => {
    if (!window.confirm(`确定要删除备份文件 ${filename} 吗？此操作不可撤销。`)) return;
    try {
      const res = await fetch(`${API_URLS.YUTU_BACKUP_DELETE}?filename=${encodeURIComponent(filename)}&username=${encodeURIComponent(currentUser || "")}`, {
        method: "DELETE"
      });
      if (res.ok) {
        toast({ description: "备份已删除" });
        if (selectedBackup === filename) setSelectedBackup("");
        loadBackups();
      }
    } catch (e) {
      toast({ description: "删除失败", variant: "destructive" });
    }
  };

  const loadBackups = async () => {
    try {
      const res = await fetch(`${API_URLS.YUTU_BACKUP_LIST}?username=${encodeURIComponent(currentUser || "")}`);
      if (res.ok) {
        const data = await res.json();
        setBackups(data.backups || []);
      }
    } catch (e) {
      console.error("加载备份列表失败:", e);
    }
  };

  const restoreBackup = async () => {
    if (!selectedBackup) {
      toast({ description: "请选择备份文件", variant: "destructive" });
      return;
    }
    const confirmMsg = restoreMode === "overwrite"
      ? "警告：覆盖模式将清空当前所有记录！确定要继续吗？"
      : "确定要从备份追加记录吗？";
    if (!window.confirm(confirmMsg)) return;

    try {
      const res = await fetch(`${API_URLS.YUTU_BACKUP_RESTORE}?username=${encodeURIComponent(currentUser || "")}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: selectedBackup, mode: restoreMode })
      });
      if (res.ok) {
        toast({ description: "恢复成功" });
        setShowBackupRestore(false);
        loadYutuHtml();
        loadYutuRecords();
      }
    } catch (e) {
      toast({ description: "恢复失败", variant: "destructive" });
    }
  };

  const initYutu = async () => {
    if (!isSuperUserUsername(currentUser)) {
      toast({ description: "只有超级用户可以初始化", variant: "destructive" });
      return false;
    }
    if (!window.confirm("确定要初始化雨途斩棘录吗？此操作将重置所有记录！")) {
      return false;
    }
    try {
      const res = await fetch(`${API_URLS.YUTU_INIT}?username=${encodeURIComponent(currentUser || "")}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" }
      });
      if (res.ok) {
        toast({ description: "雨途斩棘录初始化成功" });
        loadYutuHtml();
        loadYutuRecords();
        return true;
      } else {
        const data = await res.json();
        toast({ description: data.detail || "初始化失败", variant: "destructive" });
      }
    } catch (e) {
      toast({ description: "初始化失败: " + (e as Error).message, variant: "destructive" });
    }
    return false;
  };

  const confirmOrganize = async () => {
    try {
      const confirmUrl = `${API_URLS.YUTU_ORGANIZE_CONFIRM}?username=${encodeURIComponent(currentUser || "")}`;
      const res = await fetch(confirmUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ records: organizedRecords })
      });
      if (res.ok) {
        toast({ description: "已确认整理结果" });
        setShowOrganizePreview(false);
        loadYutuRecords();
        loadYutuHtml();
      }
    } catch (e) {
      toast({ description: "确认失败", variant: "destructive" });
    }
  };

  // 总结分析任务完成情况和亮点
  const [showSuccessSummary, setShowSuccessSummary] = useState(false);
  const [successSummary, setSuccessSummary] = useState<string>("");
  const summarizeSuccessPoints = async () => {
    if (!hasAnalysisCompleted) return;
    setIsRecordingKnowledge(true);

    try {
      const aiMessages = messages.filter(m => m.sender === "ai" && m.content);
      if (aiMessages.length === 0) {
        toast({ description: "暂无分析内容", variant: "destructive" });
        setIsRecordingKnowledge(false);
        return;
      }

      const lastContent = aiMessages[aiMessages.length - 1].content;
      const prompt = `请从以下分析内容中提取本次分析的亮点和成功要点（最多10条，总300字以内）。只列出要点，用简洁的中文描述。
分析内容摘要：${lastContent.slice(0, 2000)}
请直接输出要点列表，每条一行，不要有额外说明。`;

      try {
        const response = await fetch("/api/chat/completions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            messages: [{ role: "user", content: prompt }],
            max_tokens: 500,
            temperature: 0.3
          })
        });

        if (response.ok) {
          const data = await response.json();
          const summary = data.choices?.[0]?.message?.content || "";
          const truncated = summary.length > 300 ? summary.slice(0, 300) + "..." : summary;
          setSuccessSummary(truncated);
        } else {
          setSuccessSummary(extractLocalSuccessPoints(lastContent));
        }
      } catch {
        setSuccessSummary(extractLocalSuccessPoints(lastContent));
      }

      setShowSuccessSummary(true);
    } finally {
      setIsRecordingKnowledge(false);
    }
  };

  // 本地提取亮点（API失败时的备选方案）
  const extractLocalSuccessPoints = (content: string): string => {
    const lines = content.split('\n').filter(l => l.trim().length > 10).slice(0, 10);
    return lines.map(l => `• ${l.trim().slice(0, 50)}${l.length > 50 ? "..." : ""}`).join('\n').slice(0, 300);
  };

  // 记录知识到雨途斩棘录
  const recordKnowledgeFromAnalysis = async () => {
    if (isRecordingKnowledge || !knowledgeBaseEnabled) return;

    setIsRecordingKnowledge(true);
    toast({ description: "正在分析并记录知识..." });

    try {
      const analysisContent = messages
        .filter(m => m.sender === "ai")
        .map(m => m.content)
        .join("\n\n---\n\n");

      if (!analysisContent) {
        toast({ description: "暂无分析内容可记录", variant: "destructive" });
        setIsRecordingKnowledge(false);
        return;
      }

      const prompt = `你是雨途斩棘录的知识提取助手。请分析以下智能体分析过程，提取其中出现的错误和解决方案。

分析过程：
${analysisContent}

请按以下JSON格式输出发现的错误和解决方案（每条记录包含error_type, error_message, solution, solution_code四个字段）：
[
  {
    "error_type": "错误类型",
    "error_message": "错误消息",
    "solution": "解决方案描述",
    "solution_code": "解决方案代码（如果没有则为空字符串）"
  }
]

如果没有发现任何错误，请返回空数组：[]`;

      const response = await fetch(API_URLS.CHAT_COMPLETIONS, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAnalysisHistoryAuthHeaders() },
        body: JSON.stringify({
          messages: [
            { role: "user", content: prompt }
          ],
          session_id: sessionId,
          username: currentUser || "default"
        })
      });

      if (response.ok) {
        const reader = response.body?.getReader();
        if (reader) {
          let result = "";
          const decoder = new TextDecoder();
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            result += decoder.decode(value);
          }

          const jsonMatch = result.match(/\[[\s\S]*\]/);
          if (jsonMatch) {
            try {
              const knowledgeRecords = JSON.parse(jsonMatch[0]);

              if (!Array.isArray(knowledgeRecords) || knowledgeRecords.length === 0) {
                toast({ description: "未发现需要记录的知识" });
                setIsRecordingKnowledge(false);
                return;
              }

              let recordedCount = 0;
              for (const record of knowledgeRecords) {
                if (record.error_type && record.error_message) {
                  const searchResult = await fetch(`${API_URLS.YUTU_SEARCH}`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                      keywords: [record.error_type, record.error_message.substring(0, 30)],
                      page: 1,
                      page_size: 5
                    })
                  });

                  if (searchResult.ok) {
                    const data = await searchResult.json();
                    const existingRecords = data.data?.items || [];
                    const isDuplicate = existingRecords.some((existing: any) =>
                      existing.error_type === record.error_type &&
                      (existing.error_message.includes(record.error_message.substring(0, 50)) ||
                       record.error_message.includes(existing.error_message.substring(0, 50)))
                    );

                    if (!isDuplicate) {
                      await handleSaveYutuRecord({
                        error_type: record.error_type,
                        error_message: record.error_message,
                        error_context: "通过分析过程自动提取",
                        solution: record.solution || "",
                        solution_code: record.solution_code || "",
                        confidence: 0.8
                      });
                      recordedCount++;
                    }
                  }
                }
              }

              toast({ description: `已记录 ${recordedCount} 条知识到雨途斩棘录` });
              loadYutuRecords();
            } catch (e) {
              console.error("解析知识记录失败:", e);
              toast({ description: "知识记录解析失败", variant: "destructive" });
            }
          }
        }
      }
    } catch (e) {
      console.error("记录知识失败:", e);
      toast({ description: "记录知识失败: " + (e as Error).message, variant: "destructive" });
    } finally {
      setIsRecordingKnowledge(false);
    }
  };

  // 更新分析完成状态（当有Answer区块时）
  useEffect(() => {
    const hasAnswer = messages.some(m =>
      m.sender === "ai" && m.conversationMode !== "chat" && m.content && /<answer>/i.test(m.content)
    );
    setHasAnalysisCompleted(hasAnswer);
  }, [messages]);

  // 登出后额外清理（组件级别的状态，不在 hooks 中管理）
  const performLogout = async () => {
    await performLogoutRaw(sessionId);
    setWorkspaceFiles([]);
    setWorkspaceTree(null);
    setAttachments([]);
    setInputValue("");
    setSideGuidanceHistory([]);
    setProjectName("");
    setShowSaveDialog(false);
    setShowProjectManager(false);
    setShowTaskTreeDialog(false);
    setTaskTreeData(null);
    setSelectedTasks(new Set());
    loadRegisteredUsers();
  };

  const normalizeKnowledgeConnectorDiscovery = (value: unknown): KnowledgeConnectorDiscoveryMap => {
    if (!value || typeof value !== "object") {
      return {};
    }
    const normalized: KnowledgeConnectorDiscoveryMap = {};
    Object.entries(value as Record<string, unknown>).forEach(([provider, rawConfig]) => {
      if (!rawConfig || typeof rawConfig !== "object") {
        return;
      }
      const source = rawConfig as Record<string, unknown>;
      const rawFields = source.fields && typeof source.fields === "object"
        ? (source.fields as Record<string, unknown>)
        : {};
      const fields = Object.fromEntries(
        Object.entries(rawFields).flatMap(([fieldName, rawField]) => {
          if (!rawField || typeof rawField !== "object") {
            return [];
          }
          const fieldSource = rawField as Record<string, unknown>;
          const options = Array.isArray(fieldSource.options)
            ? fieldSource.options
                .map((option) => {
                  if (!option || typeof option !== "object") {
                    return null;
                  }
                  const optionSource = option as Record<string, unknown>;
                  const optionValue = String(optionSource.value || "").trim();
                  if (!optionValue) {
                    return null;
                  }
                  return {
                    value: optionValue,
                    label: String(optionSource.label || optionValue),
                    description: typeof optionSource.description === "string" ? optionSource.description : undefined,
                  };
                })
                .filter((option): option is NonNullable<typeof option> => Boolean(option))
            : [];
          return [[fieldName, {
            label: String(fieldSource.label || fieldName),
            options,
            placeholder: typeof fieldSource.placeholder === "string" ? fieldSource.placeholder : undefined,
            allow_manual_input: Boolean(fieldSource.allow_manual_input),
          }]];
        })
      );
      normalized[provider] = {
        provider: typeof source.provider === "string" ? source.provider : provider,
        fields,
        message: typeof source.message === "string" ? source.message : undefined,
      };
    });
    return normalized;
  };


  const applyKnowledgeSettings = (settings: any) => {
    const defaultConnectors = createDefaultKnowledgeConnectors();
    setKnowledgeBaseEnabled(Boolean(settings?.knowledge_base_enabled));
    setExternalKnowledgeEnabled(Boolean(settings?.providers_enabled));
    const internalPreferences = settings?.internal_preferences || {};
    if (internalPreferences.preferred_view === "html" || internalPreferences.preferred_view === "table") {
      setKnowledgePreferredView(internalPreferences.preferred_view);
    }
    setShowKnowledgeHints(Boolean(internalPreferences.show_hints));
    setAutoOpenYutuAfterAnalysis(Boolean(internalPreferences.auto_open_yutu_after_analysis));

    const nextOnyx = settings?.onyx || {};
    setOnyxConfig({
      enabled: Boolean(nextOnyx.enabled),
      base_url: nextOnyx.base_url || "http://localhost:3000",
      api_key: "",
      search_path: nextOnyx.search_path || "/api/chat/search",
      has_api_key: Boolean(nextOnyx.has_api_key),
    });

    const nextDify = settings?.dify || {};
    setDifyConfig({
      enabled: Boolean(nextDify.enabled),
      base_url: nextDify.base_url || "http://localhost/v1",
      api_key: "",
      resource_mode: nextDify.resource_mode === "workflow" || nextDify.resource_mode === "dataset" ? nextDify.resource_mode : "auto",
      workflow_id: nextDify.workflow_id || "",
      dataset_id: nextDify.dataset_id || "",
      has_api_key: Boolean(nextDify.has_api_key),
    });

    const connectorMap = new Map(
      (Array.isArray(settings?.connectors) ? settings.connectors : [])
        .filter((item: any) => item && item.id && item.id !== "onyx" && item.id !== "dify")
        .map((item: any) => [item.id, item]),
    );
    setKnowledgeConnectors(defaultConnectors.map((connector) => {
      const loaded = (connectorMap.get(connector.id) || {}) as Partial<KnowledgeConnectorConfig>;
      return {
        ...connector,
        ...loaded,
        api_key: "",
        has_api_key: Boolean(loaded.has_api_key),
        password: "",
        has_password: Boolean(loaded.has_password),
      };
    }));

    setKnowledgeTestResults(settings?.test_status || {});
    setKnowledgeSettingsLoaded(true);
  };

  const loadKnowledgeConfig = useCallback(async (options?: { silent?: boolean }) => {
    setIsLoadingKnowledgeConfig(true);
    try {
      const endpoint = currentUser
        ? `${API_URLS.CONFIG_KNOWLEDGE_GET}?username=${encodeURIComponent(currentUser)}`
        : API_URLS.KB_SETTINGS_GET;
      const response = await fetch(endpoint);
      const data = await response.json();
      if (data.success) {
        applyKnowledgeSettings(data.settings || {});
        setKnowledgeConnectorDiscovery({});
      } else {
        if (!options?.silent) {
          toast({ description: `知识库配置加载失败: ${data.message || "未知错误"}`, variant: "destructive" });
        }
      }
    } catch (error) {
      console.error("Load knowledge config error:", error);
      if (!options?.silent) {
        toast({ description: "知识库配置加载失败", variant: "destructive" });
      }
    } finally {
      setIsLoadingKnowledgeConfig(false);
    }
  }, [currentUser, toast]);

  const buildKnowledgeSettingsPayload = () => {
    const onyxApiKey = onyxConfig.api_key || (onyxConfig.has_api_key ? "••••••••" : "");
    const difyApiKey = difyConfig.api_key || (difyConfig.has_api_key ? "••••••••" : "");
    const serializedConnectors = [
      {
        id: "onyx",
        type: "onyx",
        label: "Onyx",
        description: "Onyx 检索接口",
        enabled: onyxConfig.enabled,
        base_url: onyxConfig.base_url,
        api_key: onyxApiKey,
        search_path: onyxConfig.search_path,
        health_path: "/api/health",
        query_path: "",
        workflow_id: "",
        dataset_id: "",
        resource_mode: "workflow",
        host: "",
        port: "",
        database: "",
        username: "",
        password: "",
        collection_name: "",
        index_name: "",
        transport: "http",
        notes: "",
      },
      {
        id: "dify",
        type: "dify",
        label: "Dify",
        description: "Dify Workflow / Dataset",
        enabled: difyConfig.enabled,
        base_url: difyConfig.base_url,
        api_key: difyApiKey,
        search_path: "",
        health_path: "",
        query_path: "",
        workflow_id: difyConfig.workflow_id,
        dataset_id: difyConfig.dataset_id,
        resource_mode: difyConfig.resource_mode,
        host: "",
        port: "",
        database: "",
        username: "",
        password: "",
        collection_name: "",
        index_name: "",
        transport: "http",
        notes: "",
      },
      ...knowledgeConnectors.map((connector) => ({
        ...connector,
        api_key: connector.api_key || (connector.has_api_key ? "••••••••" : ""),
        password: connector.password || (connector.has_password ? "••••••••" : ""),
      })),
    ];

    return {
      knowledge_base_enabled: knowledgeBaseEnabled,
      providers_enabled: externalKnowledgeEnabled,
      internal_preferences: {
        preferred_view: knowledgePreferredView,
        show_hints: showKnowledgeHints,
        auto_open_yutu_after_analysis: autoOpenYutuAfterAnalysis,
      },
      onyx: {
        enabled: onyxConfig.enabled,
        base_url: onyxConfig.base_url,
        api_key: onyxApiKey,
        search_path: onyxConfig.search_path,
      },
      dify: {
        enabled: difyConfig.enabled,
        base_url: difyConfig.base_url,
        api_key: difyApiKey,
        resource_mode: difyConfig.resource_mode,
        workflow_id: difyConfig.workflow_id,
        dataset_id: difyConfig.dataset_id,
      },
      connectors: serializedConnectors,
    };
  };

  const loadConfigSnapshots = useCallback(async () => {
    if (!currentUser) {
      setConfigSnapshots([]);
      return;
    }
    setIsLoadingConfigSnapshots(true);
    try {
      const response = await fetch(`${API_URLS.CONFIG_SNAPSHOTS_GET}?username=${encodeURIComponent(currentUser)}`);
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data?.success === false) {
        throw new Error(data?.detail || data?.message || "配置快照列表加载失败");
      }
      setConfigSnapshots(Array.isArray(data?.snapshots) ? data.snapshots : []);
    } catch (error) {
      const message = error instanceof Error ? error.message : "配置快照列表加载失败";
      toast({ description: message, variant: "destructive", placement: "system" });
    } finally {
      setIsLoadingConfigSnapshots(false);
    }
  }, [currentUser, toast]);

  useEffect(() => {
    if (
      showSystemSettings &&
      systemSettingsTab === "loginActivity" &&
      currentUser &&
      isSuperUserUsername(currentUser)
    ) {
      void loadConfigSnapshots();
    }
  }, [currentUser, loadConfigSnapshots, showSystemSettings, systemSettingsTab]);

  const buildConfigSnapshotUiState = useCallback(() => {
    const buildRolePayload = (role: ModelConfigRole) => {
      const { normalizedCurrent, providers } = getModelRolePersistence(role);
      return {
        selected_id: normalizedCurrent.id,
        providers,
      };
    };

    return {
      models: {
        roles: {
          analysis: buildRolePayload("analysis"),
          vector: buildRolePayload("vector"),
          parsing: buildRolePayload("parsing"),
        },
      },
      database: {
        db_type: dbType,
        db_config: dbConfig,
        saved_connections: savedDbConnections,
        selected_ids: selectedDbSourceIds,
      },
      knowledge: {
        preferred_view: knowledgePreferredView,
        show_hints: showKnowledgeHints,
        auto_open_yutu_after_analysis: autoOpenYutuAfterAnalysis,
        persisted_settings: buildKnowledgeSettingsPayload(),
      },
      analysis_history: analysisHistorySettings,
    };
  }, [
    analysisHistorySettings,
    autoOpenYutuAfterAnalysis,
    dbConfig,
    dbType,
    knowledgePreferredView,
    savedDbConnections,
    selectedDbSourceIds,
    showKnowledgeHints,
  ]);

  const handleSaveConfigSnapshot = useCallback(async (name?: string) => {
    if (!currentUser) {
      toast({ description: "请先登录后再保存配置快照", variant: "destructive", placement: "system" });
      return;
    }
    setIsSavingConfigSnapshot(true);
    try {
      const response = await fetch(API_URLS.CONFIG_SNAPSHOTS_SAVE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: currentUser,
          name: String(name || "").trim(),
          ui_state: buildConfigSnapshotUiState(),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data?.success === false) {
        throw new Error(data?.detail || data?.message || "配置快照保存失败");
      }
      toast({ description: data?.message || "配置快照已保存", placement: "system" });
      await loadConfigSnapshots();
    } catch (error) {
      const message = error instanceof Error ? error.message : "配置快照保存失败";
      toast({ description: message, variant: "destructive", placement: "system" });
    } finally {
      setIsSavingConfigSnapshot(false);
    }
  }, [buildConfigSnapshotUiState, currentUser, loadConfigSnapshots, toast]);

  const handleLoadConfigSnapshot = useCallback(async (snapshotId: string) => {
    if (!currentUser) {
      toast({ description: "请先登录后再加载配置快照", variant: "destructive", placement: "system" });
      return;
    }
    setLoadingConfigSnapshotId(snapshotId);
    try {
      const response = await fetch(`${API_URLS.CONFIG_SNAPSHOTS_SAVE}/${encodeURIComponent(snapshotId)}/load`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: currentUser }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data?.success === false) {
        throw new Error(data?.detail || data?.message || "配置快照加载失败");
      }

      const uiState = data?.ui_state && typeof data.ui_state === "object" ? data.ui_state : {};
      const normalizedRoles = normalizeModelProviderRoles(uiState.models, startupMode);
      MODEL_CONFIG_ROLE_OPTIONS.forEach(({ id }) => {
        applyModelRoleStateToFrontend(id, normalizedRoles[id]);
      });

      const databaseState = uiState.database && typeof uiState.database === "object" ? uiState.database : {};
      if (typeof databaseState.db_type === "string") {
        handleDbTypeChange(databaseState.db_type);
      }
      if (databaseState.db_config && typeof databaseState.db_config === "object") {
        setDbConfig((prev) => ({
          ...prev,
          ...(databaseState.db_config as typeof prev),
        }));
      }
      if (Array.isArray(databaseState.saved_connections)) {
        setSavedDbConnections(databaseState.saved_connections);
      }
      if (Array.isArray(databaseState.selected_ids)) {
        setSelectedDbSourceIds(databaseState.selected_ids);
        setDataSourceSelection((prev) => ({
          ...prev,
          selectedDbSourceIds: databaseState.selected_ids,
        }));
        setSourceSelectionExplicit(true);
      }

      const knowledgeState = uiState.knowledge && typeof uiState.knowledge === "object" ? uiState.knowledge : {};
      if (typeof knowledgeState.preferred_view === "string") {
        setKnowledgePreferredView(knowledgeState.preferred_view === "table" ? "table" : "html");
      }
      if (typeof knowledgeState.show_hints === "boolean") {
        setShowKnowledgeHints(knowledgeState.show_hints);
      }
      if (typeof knowledgeState.auto_open_yutu_after_analysis === "boolean") {
        setAutoOpenYutuAfterAnalysis(knowledgeState.auto_open_yutu_after_analysis);
      }
      if (knowledgeState.persisted_settings && typeof knowledgeState.persisted_settings === "object") {
        applyKnowledgeSettings(knowledgeState.persisted_settings);
      } else {
        await loadKnowledgeConfig({ silent: true });
      }

      if (uiState.analysis_history && typeof uiState.analysis_history === "object") {
        setAnalysisHistorySettings({
          ...DEFAULT_ANALYSIS_HISTORY_SETTINGS,
          ...uiState.analysis_history,
        });
      }

      setKnowledgeConnectorDiscovery({});
      setCaseFindingConfigReloadToken((value) => value + 1);
      toast({ description: data?.message || "配置快照已加载", placement: "system" });
      await loadConfigSnapshots();
    } catch (error) {
      const message = error instanceof Error ? error.message : "配置快照加载失败";
      toast({ description: message, variant: "destructive", placement: "system" });
    } finally {
      setLoadingConfigSnapshotId(null);
    }
  }, [
    applyModelRoleStateToFrontend,
    currentUser,
    handleDbTypeChange,
    loadConfigSnapshots,
    loadKnowledgeConfig,
    setDbConfig,
    startupMode,
    toast,
  ]);

  const handleDeleteConfigSnapshot = useCallback(async (snapshotId: string) => {
    if (!currentUser) {
      toast({ description: "请先登录后再删除配置快照", variant: "destructive", placement: "system" });
      return;
    }
    setDeletingConfigSnapshotId(snapshotId);
    try {
      const response = await fetch(`${API_URLS.CONFIG_SNAPSHOTS_DELETE}/${encodeURIComponent(snapshotId)}`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: currentUser }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data?.success === false) {
        throw new Error(data?.detail || data?.message || "配置快照删除失败");
      }
      toast({ description: data?.message || "配置快照已删除", placement: "system" });
      await loadConfigSnapshots();
    } catch (error) {
      const message = error instanceof Error ? error.message : "配置快照删除失败";
      toast({ description: message, variant: "destructive", placement: "system" });
    } finally {
      setDeletingConfigSnapshotId(null);
    }
  }, [currentUser, loadConfigSnapshots, toast]);

  const handleApplyManualCaseAnalysis = useCallback((analysisPrompt: string) => {
    const nextPrompt = String(analysisPrompt || "").trim();
    if (!nextPrompt) {
      return;
    }
    setComposerHeightMode("auto");
    setInputValue(nextPrompt);
    setIsComposerCollapsed(false);
    setShowSystemSettings(false);
    toast({ description: "已将案件要素转入分析输入框，可直接发送", placement: "system" });
  }, [toast]);

  const resolveCaseFindingHandoffDbSourceIds = useCallback(() => {
    const validIds = new Set(savedDbConnections.map((item) => item.id));
    const explicitIds = effectiveSelectedDbSourceIds.filter((id) => validIds.has(id));
    if (explicitIds.length) {
      return explicitIds;
    }
    const rememberedIds = (dataSourceSelection.selectedDbSourceIds || []).filter((id) => validIds.has(id));
    if (rememberedIds.length) {
      return rememberedIds;
    }
    if (savedDbConnections.length === 1) {
      return [savedDbConnections[0].id];
    }
    return [] as string[];
  }, [dataSourceSelection.selectedDbSourceIds, effectiveSelectedDbSourceIds, savedDbConnections]);

  const resetToFreshAnalysisSession = useCallback(async (options?: { suppressToast?: boolean }) => {
    if (isTyping || isUploading) {
      toast({ description: "正在执行或导入文件，暂时无法开启新会话", variant: "destructive" });
      return null;
    }
    if (userWorkspace.syncItems.some(item => item.status === "pending" || item.status === "saving")) {
      toast({ description: "成果正在保存到本机工作空间，请待同步完成后开启新分析。", variant: "destructive" });
      return null;
    }

    pendingCaseFindingAutoSendRef.current = null;
    setConversationMode("analysis");

    suppressWorkspaceRefreshCount.current += 1;
    try {
      await fetch(`${API_URLS.WORKSPACE_CLEAR}?session_id=${sessionId}&username=${currentUser || "default"}`, {
        method: "DELETE",
      });
    } catch (e) {
      console.warn("Failed to clear workspace for new session", e);
    } finally {
      suppressWorkspaceRefreshCount.current -= 1;
    }

    setWorkspaceFiles([]);
    setWorkspaceTree(null);
    setAttachments([]);
    setHistoryInputs([]);
    setCollapsedSections({});
    setManualLocks({});
    setProjectName("");
    setSideGuidanceHistory([]);
    setSelectedAnalysisHistoryRun(null);
    setAnalysisHistoryEvents([]);
    runtimeTraceExcludeRunIdRef.current = null;
    setRuntimeAnalysisRun(null);
    setRuntimeAnalysisEvents([]);
    setHasAnalysisCompleted(false);
    setShowTaskTreeDialog(false);
    setTaskTreeData(null);
    setSelectedTasks(new Set());
    setMessages([createWelcomeMessage()]);
    localStorage.removeItem(CHAT_STORAGE_KEY);
    setInputValue("");
    setCodeEditorContent("");
    manualStepNavigationRef.current = false;
    setActiveSection("");

    const newSid = `session_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
    localStorage.setItem("sessionId", newSid);
    setSessionId(newSid);

    if (!options?.suppressToast) {
      toast({ description: "已开启全新分析会话" });
    }
    return newSid;
  }, [currentUser, isTyping, isUploading, sessionId, toast, userWorkspace.syncItems]);

  const handleOpenCaseFindingTaskInHome = useCallback((
    analysisPrompt: string,
    meta?: {
      taskId: string;
      taskTitle: string;
      taskStatus: string;
      taskStatusLabel?: string;
      caseTitle?: string;
      objective?: string;
      progressLabel?: string;
      resultSummary?: string;
      deliveryDir?: string;
      outputPath?: string;
      reportFormats?: string[];
      artifactPaths?: string[];
      itemId?: string;
      hypothesisId?: string;
      autoSend?: boolean;
    },
  ) => {
    void (async () => {
      const nextPrompt = String(analysisPrompt || "").trim();
      if (!nextPrompt) {
        return;
      }

      const artifactPaths = (Array.isArray(meta?.artifactPaths) ? meta?.artifactPaths : [])
        .map((value) => String(value || "").trim())
        .filter(Boolean)
        .slice(0, 12);
      const candidatePaths = [
        ...artifactPaths,
        String(meta?.outputPath || "").trim(),
        String(meta?.deliveryDir || "").trim(),
      ].filter(Boolean);
      const preferredCategory = candidatePaths.reduce<OutputCategoryId | null>((matched, rawPath) => {
        if (matched) {
          return matched;
        }
        const normalizedPath = String(rawPath || "").replace(/\\/g, "/").trim();
        if (!normalizedPath) {
          return null;
        }
        const name = normalizedPath.split("/").filter(Boolean).pop() || normalizedPath;
        const extension = normalizeWorkspaceExtension(name, "");
        const category = getWorkspaceOutputCategory(name, normalizedPath, extension);
        return category === "other" ? null : category;
      }, null) || "reports";

      const nextSessionId = await resetToFreshAnalysisSession({ suppressToast: true });
      if (!nextSessionId) {
        return;
      }

      const confirmedSelectedDbSourceIds = resolveCaseFindingHandoffDbSourceIds();
      const shouldAutoSend = Boolean(meta?.autoSend) && confirmedSelectedDbSourceIds.length > 0;
      pendingCaseFindingAutoSendRef.current = shouldAutoSend
        ? {
            sessionId: nextSessionId,
            prompt: nextPrompt,
            confirmedSelectedDbSourceIds,
          }
        : null;

      setShowCaseFindingWorkbench(false);
      setShowSystemSettings(false);
      setIsLeftPanelDocked(false);
      setComposerHeightMode("auto");
      setInputValue(nextPrompt);
      setIsComposerCollapsed(false);
      setActiveWorkspaceOutputCategory(preferredCategory);

      if (Boolean(meta?.autoSend) && !shouldAutoSend) {
        toast({
          description: meta?.taskTitle
            ? `已开启全新分析并载入任务：${meta.taskTitle}。当前未锁定数据库数据源，请确认后再发送。`
            : "已开启全新分析并载入任务，但当前未锁定数据库数据源，请确认后再发送。",
          placement: "system",
        });
        return;
      }

      toast({
        description: shouldAutoSend
          ? (meta?.taskTitle ? `已开启全新分析并自动接管任务：${meta.taskTitle}` : "已开启全新分析并自动接管当前任务")
          : (meta?.taskTitle ? `已开启全新分析，接管任务已写入输入框：${meta.taskTitle}` : "已开启全新分析，接管任务已写入输入框"),
        placement: "system",
      });
    })();
  }, [resetToFreshAnalysisSession, resolveCaseFindingHandoffDbSourceIds, toast]);

  useEffect(() => {
    if (typeof window === "undefined" || isLoggedIn || !isLoopbackHandoffOrigin(window.location.hostname)) return;
    const handoffId = new URLSearchParams(window.location.search).get("haisee_handoff");
    if (!handoffId || attemptedHaiSeeAutoLoginRef.current === handoffId) return;
    attemptedHaiSeeAutoLoginRef.current = handoffId;
    void loginAsHaiSeeHandoffUser().catch((error) => {
      const message = error instanceof Error ? error.message : "无法自动登录 DeepAnalyze";
      setShowAuthModal(true);
      toast({ description: `${message}，请手动登录后继续接收任务。`, variant: "destructive", placement: "system" });
    });
  }, [isLoggedIn, loginAsHaiSeeHandoffUser, setShowAuthModal, toast]);

  useEffect(() => {
    if (!isLoggedIn || !sessionId || typeof window === "undefined") return;
    const handoffId = new URLSearchParams(window.location.search).get("haisee_handoff");
    if (!handoffId || appliedHaiSeeHandoffRef.current === handoffId) return;
    appliedHaiSeeHandoffRef.current = handoffId;
    void (async () => {
      try {
        const response = await fetch(`${API_URLS.HAISEE_HANDOFFS}/${encodeURIComponent(handoffId)}`);
        const handoff = await response.json().catch(() => ({}));
        const prompt = String(handoff?.prompt || "").trim();
        if (!response.ok || !prompt) {
          throw new Error(handoff?.detail || "未能读取 HaiSee 交接任务");
        }
        const nextSessionId = await resetToFreshAnalysisSession({ suppressToast: true });
        if (!nextSessionId) {
          appliedHaiSeeHandoffRef.current = null;
          return;
        }
        setShowCaseFindingWorkbench(false);
        setShowSystemSettings(false);
        setComposerHeightMode("auto");
        setInputValue(prompt);
        setIsComposerCollapsed(false);
        const consumeResponse = await fetch(`${API_URLS.HAISEE_HANDOFFS}/${encodeURIComponent(handoffId)}/consume`, { method: "POST" });
        if (!consumeResponse.ok) {
          const payload = await consumeResponse.json().catch(() => ({}));
          throw new Error(payload?.detail || "HaiSee 交接任务确认失败");
        }
        window.history.replaceState({}, "", window.location.pathname);
        const title = String(handoff?.title || "").trim();
        toast({
          description: title ? `已开启全新分析会话，HaiSee 任务已写入输入框：${title}` : "已开启全新分析会话，HaiSee 任务已写入输入框",
          placement: "system",
        });
      } catch (error) {
        appliedHaiSeeHandoffRef.current = null;
        const message = error instanceof Error ? error.message : "HaiSee 交接任务加载失败";
        toast({ description: message, variant: "destructive", placement: "system" });
      }
    })();
  }, [isLoggedIn, resetToFreshAnalysisSession, sessionId, toast]);

  const getComposerMaxHeight = useCallback(() => {
    if (typeof window === "undefined") {
      return composerDefaultHeight;
    }
    const paneHeight = messagesContainerRef.current?.parentElement?.clientHeight || window.innerHeight;
    return Math.max(composerMinHeight, Math.floor(paneHeight * composerMaxHeightRatio));
  }, [composerDefaultHeight, composerMaxHeightRatio, composerMinHeight]);

  const syncComposerHeightToContent = useCallback(() => {
    if (isComposerCollapsed || composerHeightMode !== "auto") {
      return;
    }
    const textarea = composerTextareaRef.current;
    if (!textarea) {
      return;
    }
    const nextHeight = Math.min(
      Math.max(textarea.scrollHeight, composerMinHeight),
      getComposerMaxHeight(),
    );
    setComposerHeight((current) => (Math.abs(current - nextHeight) <= 1 ? current : nextHeight));
  }, [composerHeightMode, composerMinHeight, getComposerMaxHeight, isComposerCollapsed]);

  const handleComposerInputChange = useCallback((event: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInputValue(event.target.value);
    if (composerHeightMode !== "auto") {
      return;
    }
    const nextHeight = Math.min(
      Math.max(event.currentTarget.scrollHeight, composerMinHeight),
      getComposerMaxHeight(),
    );
    setComposerHeight((current) => (Math.abs(current - nextHeight) <= 1 ? current : nextHeight));
  }, [composerHeightMode, composerMinHeight, getComposerMaxHeight]);

  const handleComposerPaste = useCallback(() => {
    setComposerHeightMode("auto");
    if (typeof window === "undefined") {
      return;
    }
    window.requestAnimationFrame(() => {
      syncComposerHeightToContent();
    });
  }, [syncComposerHeightToContent]);

  const handleComposerResizeMove = useCallback((event: MouseEvent) => {
    const resizeState = composerResizeStateRef.current;
    if (!resizeState.active) {
      return;
    }
    const delta = resizeState.startY - event.clientY;
    const nextHeight = Math.min(
      Math.max(resizeState.startHeight + delta, composerMinHeight),
      getComposerMaxHeight(),
    );
    setComposerHeight(nextHeight);
  }, [composerMinHeight, getComposerMaxHeight]);

  const stopComposerResize = useCallback(() => {
    composerResizeStateRef.current.active = false;
    window.removeEventListener("mousemove", handleComposerResizeMove);
    window.removeEventListener("mouseup", stopComposerResize);
  }, [handleComposerResizeMove]);

  const startComposerResize = useCallback((event: React.MouseEvent<HTMLButtonElement>) => {
    event.preventDefault();
    setComposerHeightMode("manual");
    composerResizeStateRef.current = {
      active: true,
      startY: event.clientY,
      startHeight: composerHeight,
    };
    window.addEventListener("mousemove", handleComposerResizeMove);
    window.addEventListener("mouseup", stopComposerResize);
  }, [composerHeight, handleComposerResizeMove, stopComposerResize]);

  const restoreComposerAutoHeight = useCallback(() => {
    setComposerHeightMode("auto");
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      syncComposerHeightToContent();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [inputValue, syncComposerHeightToContent]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const pane = messagesContainerRef.current?.parentElement;
    if (!pane || typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver(() => {
      const maxHeight = getComposerMaxHeight();
      setComposerHeight((current) => Math.min(Math.max(current, composerMinHeight), maxHeight));
      window.requestAnimationFrame(() => {
        syncComposerHeightToContent();
      });
    });
    observer.observe(pane);
    return () => observer.disconnect();
  }, [composerMinHeight, getComposerMaxHeight, syncComposerHeightToContent]);

  useEffect(() => () => {
    if (typeof window === "undefined") {
      return;
    }
    window.removeEventListener("mousemove", handleComposerResizeMove);
    window.removeEventListener("mouseup", stopComposerResize);
  }, [handleComposerResizeMove, stopComposerResize]);

  const handleSaveKnowledgeConfig = async () => {
    setIsSavingKnowledgeConfig(true);
    try {
      const payload = buildKnowledgeSettingsPayload();
      // 保存到全局设置（兼容旧行为）
      const response = await fetch(API_URLS.KB_SETTINGS_SAVE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (data.success) {
        applyKnowledgeSettings(data.settings || {});
        if (typeof window !== "undefined") {
          localStorage.setItem("knowledgeBaseEnabled", knowledgeBaseEnabled ? "true" : "false");
          localStorage.setItem(
            "knowledgeSettings",
            JSON.stringify({
              preferredView: knowledgePreferredView,
              showKnowledgeHints,
              autoOpenYutuAfterAnalysis,
            })
          );
        }
        // 同时保存到用户本地配置文件
        try {
          await fetch(
            `${API_URLS.CONFIG_KNOWLEDGE_SAVE}?username=${currentUser || "default"}`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ username: currentUser || "default", settings: payload }),
            }
          );
        } catch { /* non-critical */ }
        toast({ description: data.message || "知识库配置已保存" });
      } else {
        toast({ description: `保存失败: ${data.message || "未知错误"}`, variant: "destructive" });
      }
    } catch (error) {
      console.error("Save knowledge config error:", error);
      toast({ description: "知识库配置保存失败", variant: "destructive" });
    } finally {
      setIsSavingKnowledgeConfig(false);
    }
  };

  const handleTestKnowledgeProvider = async (provider: string) => {
    setKnowledgeTestTarget(provider);
    setKnowledgeConnectorDiscovery((prev) => {
      if (provider === "all") {
        return {};
      }
      if (!(provider in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[provider];
      return next;
    });
    try {
      const response = await fetch(API_URLS.KB_TEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider,
          username: currentUser || "default",
          settings: buildKnowledgeSettingsPayload(),
        }),
      });
      const data = await response.json();
      if (Array.isArray(data.results)) {
        const nextResults: Record<string, { status: string; message: string; tested_at: string | null }> = {};
        const nextDiscovery: KnowledgeConnectorDiscoveryMap = {};
        data.results.forEach((item: any) => {
          nextResults[item.provider] = {
            status: item.status,
            message: item.message,
            tested_at: item.tested_at || null,
          };
          if (item.discovery && typeof item.discovery === "object") {
            Object.assign(nextDiscovery, normalizeKnowledgeConnectorDiscovery({ [item.provider]: item.discovery }));
          }
        });
        setKnowledgeTestResults((prev) => ({ ...prev, ...nextResults }));
        setKnowledgeConnectorDiscovery((prev) => ({
          ...prev,
          ...nextDiscovery,
        }));
      } else if (data.discovery && typeof data.discovery === "object") {
        setKnowledgeConnectorDiscovery((prev) => ({
          ...prev,
          ...normalizeKnowledgeConnectorDiscovery({ [provider]: data.discovery }),
        }));
      }
      if (data.settings) {
        applyKnowledgeSettings(data.settings);
      }
      if (data.success) {
        const providerLabels: Record<string, string> = {
          all: "知识服务",
          onyx: "Onyx",
          dify: "Dify",
          ragflow: "RagFlow",
          fastgpt: "FastGPT",
          flowise: "Flowise",
          qdrant: "Qdrant",
          milvus: "Milvus",
          weaviate: "Weaviate",
          pgvector: "pgvector",
          elasticsearch: "Elasticsearch",
          generic_http: "Generic HTTP",
          mcp: "MCP Connector",
        };
        toast({ description: provider === "all" ? "知识服务测试通过" : `${providerLabels[provider] || provider} 测试通过` });
      } else {
        const errorMessage = data.message || data.results?.find((item: any) => !item.success)?.message || "测试失败";
        toast({ description: errorMessage, variant: "destructive" });
      }
    } catch (error) {
      console.error("Test knowledge provider error:", error);
      toast({ description: "知识服务测试请求失败", variant: "destructive" });
    } finally {
      setKnowledgeTestTarget(null);
    }
  };


  // 监听登录状态变化以同步项目列表
  useEffect(() => {
    if (showProjectManager && isLoggedIn) {
      listProjects();
    }
  }, [showProjectManager, isLoggedIn]);

  // 更新主题 class
  const updateThemeClass = (isDark: boolean) => {
    if (typeof document !== "undefined") {
      if (isDark) {
        document.documentElement.classList.add("dark");
      } else {
        document.documentElement.classList.remove("dark");
      }
    }
  };

  // 获取某条消息之前最近的用户问题内容
  const getPrevUserQuestionText = (index: number): string => {
    for (let i = index - 1; i >= 0; i--) {
      const m = messages[i];
      if (m && m.sender === "user") return m.content || "";
    }
    return "";
  };

  const buildReportFilename = (question: string) => {
    const clean = (question || "").replace(/\s+/g, " ").trim();
    let tokens = clean.split(/\s+/).filter(Boolean);
    let base = "";
    if (tokens.length <= 1) {
      // 中文/无空格：直接取前 5 个字符，不再用下划线
      base = clean.replace(/\s+/g, "").slice(0, 5);
    } else {
      // 英文/有空格：取前 5 个词，用下划线连接
      base = tokens
        .slice(0, 5)
        .map((t) => t.replace(/[\\/:*?"<>|]/g, ""))
        .filter(Boolean)
        .join("_");
    }
    base = base.slice(0, 120);
    return `Report_${base || "Untitled"}.pdf`;
  };

  const exportReportBackend = async () => {
    try {
      const payloadMessages = messages
        .filter((m) => !m.localOnly)
        .map((msg) => ({
          role: msg.sender === "user" ? "user" : "assistant",
          content: msg.content,
        }));
      const title = getPrevUserQuestionText(messages.length);
      const res = await fetch(API_URLS.EXPORT_REPORT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          messages: payloadMessages,
          title,
          session_id: sessionId,
          analysis_language: analysisLanguage,
          report_types: reportTypes,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const md = data?.md;
      toast({ description: `已提交并生成: ${md}` });
      await loadWorkspaceFiles();
      await loadWorkspaceTree?.();
    } catch (e) {
      console.error("backend export error", e);
      toast({ description: "导出失败", variant: "destructive" });
    }
  };

  useEffect(() => {
    exportReportBackendRef.current = exportReportBackend;
  }, [exportReportBackend]);

  // 切换主题
  const toggleTheme = () => {
    const newDarkMode = !isDarkMode;
    setIsDarkMode(newDarkMode);
    updateThemeClass(newDarkMode);

    // 保存到 localStorage
    if (typeof window !== "undefined") {
      localStorage.setItem("theme", newDarkMode ? "dark" : "light");
    }
  };

  // 处理拖动调整大小
  const handleMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    const startY = e.clientY;
    const startHeight = editorHeight;

    const handleMouseMove = (e: MouseEvent) => {
      const container = document.querySelector(".editor-container");
      if (!container) return;

      const containerRect = container.getBoundingClientRect();
      const deltaY = e.clientY - startY;
      const containerHeight = containerRect.height;
      const deltaPercent = (deltaY / containerHeight) * 100;

      const newHeight = Math.min(Math.max(startHeight + deltaPercent, 20), 80);
      setEditorHeight(newHeight);
    };

    const handleMouseUp = () => {
      document.removeEventListener("mousemove", handleMouseMove);
      document.removeEventListener("mouseup", handleMouseUp);
    };

    document.addEventListener("mousemove", handleMouseMove);
    document.addEventListener("mouseup", handleMouseUp);
  };

  const stopGeneration = () => {
    runtimeTraceExcludeRunIdRef.current = runtimeAnalysisRun?.run_id || runtimeTraceExcludeRunIdRef.current;
    setRuntimeAnalysisRun(null);
    setRuntimeAnalysisEvents([]);
    analysisEpochRef.current += 1;
    setShowStallDialog(false);
    setIsLoadingRuntimeAnalysisTrace(false);
    if (abortControllerRef.current) {
      void activeStreamReaderRef.current?.cancel().catch(() => undefined);
      try {
        abortControllerRef.current.abort();
      } catch {
        // User-initiated cancellation is expected; no UI error should be shown.
      }
      activeStreamReaderRef.current = null;
      abortControllerRef.current = null;
    }
    setIsTyping(false);
    setIsAnalyzing(false);
    setStreamingMessageId(null);
    if (streamRafRef.current) {
      cancelAnimationFrame(streamRafRef.current);
      streamRafRef.current = null;
    }
    toast({ description: "已停止生成" });
  };

  // 卡住后「取消」：当前请求已在检测到卡住时中止，这里仅关闭对话框
  const cancelStalledAnalysis = () => {
    setShowStallDialog(false);
  };

  // 卡住后「重试」：保持当前会话与连续性，追加一条续传指令后重新发起请求
  const retryStalledAnalysis = () => {
    setShowStallDialog(false);
    const retry = buildAnalysisRetry(analysisRetryContextRef.current, `${currentUser}:${sessionId}`);
    if (!retry) {
      toast({ description: "当前会话没有可重试的请求，请重新发送分析要求。" });
      return;
    }
    void handleSendMessage(retry.message, retry.options);
  };

  // 节流滚动到底部

  const scrollToBottom = useCallback((force: boolean = false) => {
    const now = Date.now();
    const timeSinceLastScroll = now - lastScrollTimeRef.current;

    // 节流：默认 100ms，强制模式下忽略
    if (!force && timeSinceLastScroll < 100) {
      return;
    }

    if (scrollRafRef.current) {
      cancelAnimationFrame(scrollRafRef.current);
    }

    scrollRafRef.current = requestAnimationFrame(() => {
      if (!manualStepNavigationRef.current && messagesContainerRef.current) {
        const container = messagesContainerRef.current;
        // 使用 behavior: auto (默认) 以确保瞬间跳转，避免 smooth 带来的滞后叠加
        container.scrollTop = container.scrollHeight;
        stickToBottomRef.current = true;
        lastScrollTimeRef.current = Date.now();
      }
      scrollRafRef.current = null;
    });
  }, []);

  // 输入完成后平滑滚动到底部（避免流式期间 setInterval 导致频繁布局计算）
  useEffect(() => {
    if (isTyping || isUploading) return;
    if (!stickToBottomRef.current) return;
    const timer = setTimeout(() => {
      if (!manualStepNavigationRef.current && stickToBottomRef.current && messagesContainerRef.current) {
        messagesContainerRef.current.scrollTo({
          top: messagesContainerRef.current.scrollHeight,
          behavior: "smooth",
        });
      }
    }, 100);
    return () => clearTimeout(timer);
  }, [isTyping]);

  // 监听消息变化
  useEffect(() => {
    if (stickToBottomRef.current) {
      // 流式输出时(streamingMessageId存在)强制滚动，消除滞后
      scrollToBottom(!!streamingMessageId);
    }
  }, [messages, scrollToBottom, streamingMessageId]);

  // 聊天消息本地缓存：加载与保存
  const [chatLoaded, setChatLoaded] = useState(false);

  // 挂载后再次从本地覆盖加载，避免 SSR 初始状态覆盖缓存
  useEffect(() => {
    try {
      if (typeof window === "undefined") return;
      const raw = localStorage.getItem(CHAT_STORAGE_KEY);
      if (raw) {
        const arr = JSON.parse(raw) as any[];
        if (Array.isArray(arr) && arr.length) {
          const restored = arr.map((m) => ({
            ...m,
            timestamp: m.timestamp ? new Date(m.timestamp) : new Date(),
          })) as Message[];
          setMessages(restored);
        }
      }
    } catch (e) {
      console.warn("post-mount load chat cache failed", e);
    }
    setChatLoaded(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    try {
      if (!chatLoaded) return; // 避免首屏用欢迎消息覆盖已有缓存
      if (typeof window === "undefined") return;

      if (saveChatTimerRef.current) {
        window.clearTimeout(saveChatTimerRef.current);
        saveChatTimerRef.current = null;
      }

      const delay = isTyping ? 1500 : 200;
      saveChatTimerRef.current = window.setTimeout(() => {
        try {
          const data = JSON.stringify(
            messages.map((m) => ({
              ...m,
              timestamp: (m.timestamp instanceof Date
                ? m.timestamp
                : new Date(m.timestamp as any)
              ).toISOString(),
            }))
          );
          localStorage.setItem(CHAT_STORAGE_KEY, data);
        } catch (e) {
          console.warn("save chat cache failed", e);
        } finally {
          saveChatTimerRef.current = null;
        }
      }, delay);
    } catch (e) {
      console.warn("save chat cache failed", e);
    }
  }, [messages, chatLoaded, isTyping]);

  // 一键清空聊天：保留欢迎消息（仅本地显示）
  const clearChat = () => {
    if (isTyping) {
      toast({ description: "执行中，暂时无法清空", variant: "destructive" });
      return;
    }
    const welcome = createWelcomeMessage();
    setMessages([welcome]);
    setShowTaskTreeDialog(false);
    setTaskTreeData(null);
    setSelectedTasks(new Set());
    try {
      if (typeof window !== "undefined") {
        localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify([welcome]));
      }
    } catch { }
    toast({ description: "已清空聊天" });
  };

  // 创建全新 Session
  const createNewSession = async () => {
    await resetToFreshAnalysisSession();
  };

  useEffect(() => {
    if (sessionId && isLoggedIn) {
      // 如果文件恢复正在进行，等待完成后再加载
      if (suppressDuringFileRestore.current) {
        const interval = setInterval(() => {
          if (!suppressDuringFileRestore.current) {
            loadWorkspaceFiles();
            loadWorkspaceTree();
            clearInterval(interval);
          }
        }, 100);
        return () => clearInterval(interval);
      }
      loadWorkspaceFiles();
      loadWorkspaceTree();
    }
  }, [sessionId, isLoggedIn, loadWorkspaceFiles, loadWorkspaceTree]);

  // 页面加载时：弹出登录对话框（仅在首次加载时）
  useEffect(() => {
    const savedKnowledgeEnabled = localStorage.getItem("knowledgeBaseEnabled");
    if (savedKnowledgeEnabled !== null) {
      setKnowledgeBaseEnabled(savedKnowledgeEnabled === "true");
    }

    const savedKnowledgeSettings = localStorage.getItem("knowledgeSettings");
    if (savedKnowledgeSettings) {
      try {
        const parsed = JSON.parse(savedKnowledgeSettings);
        if (parsed.preferredView === "html" || parsed.preferredView === "table") {
          setKnowledgePreferredView(parsed.preferredView);
        }
        if (typeof parsed.showKnowledgeHints === "boolean") {
          setShowKnowledgeHints(parsed.showKnowledgeHints);
        }
        if (typeof parsed.autoOpenYutuAfterAnalysis === "boolean") {
          setAutoOpenYutuAfterAnalysis(parsed.autoOpenYutuAfterAnalysis);
        }
      } catch {
        // ignore invalid local knowledge settings
      }
    }

    const savedReportTypes = localStorage.getItem("reportTypes");
    if (savedReportTypes) {
      try {
        const parsed = JSON.parse(savedReportTypes);
        if (Array.isArray(parsed) && parsed.length > 0) {
          const filtered = parsed.filter((item) => typeof item === "string" && REPORT_TYPE_SET.has(item));
          if (filtered.length > 0) {
            setReportTypes(filtered);
            setPendingReportTypes(filtered);
          }
        }
      } catch {
        // ignore invalid report types cache
      }
    }

    const savedDockedState = localStorage.getItem(LEFT_PANEL_DOCKED_STORE_KEY);
    if (savedDockedState !== null) {
      setIsLeftPanelDocked(savedDockedState === "true");
    }

    const savedRightDockedState = localStorage.getItem(
      RIGHT_PANEL_DOCKED_STORE_KEY
    );
    if (savedRightDockedState !== null) {
      setIsRightPanelDocked(savedRightDockedState === "true");
    }

    const applyLoadedRoleState = (role: ModelConfigRole, roleState?: Partial<ModelProviderRoleState> | null) => {
      const resolved = resolveModelRoleState(roleState, startupMode);
      if (role === "analysis") {
        setModelProviderLibrary(resolved.library);
        setModelProviderConfig(resolved.config);
        setModelHeadersInput(resolved.headersInput);
        return;
      }
      if (role === "vector") {
        setVectorModelProviderLibrary(resolved.library);
        setVectorModelProviderConfig(resolved.config);
        setVectorModelHeadersInput(resolved.headersInput);
        return;
      }
      setParsingModelProviderLibrary(resolved.library);
      setParsingModelProviderConfig(resolved.config);
      setParsingModelHeadersInput(resolved.headersInput);
    };

    let hasLoadedModelProvider = false;
    const savedModelRoleStore = localStorage.getItem(MODEL_PROVIDER_ROLES_STORE_KEY);
    if (savedModelRoleStore) {
      try {
        const parsedRoles = JSON.parse(savedModelRoleStore);
        const normalizedRoles = normalizeModelProviderRoles(parsedRoles, startupMode);
        MODEL_CONFIG_ROLE_OPTIONS.forEach(({ id }) => {
          applyLoadedRoleState(id, normalizedRoles[id]);
        });
        hasLoadedModelProvider = true;
      } catch {
        // ignore invalid role store cache
      }
    }

    if (!hasLoadedModelProvider) {
      const savedModelProviderStore = localStorage.getItem(MODEL_PROVIDER_STORE_KEY);
      if (savedModelProviderStore) {
        try {
          const parsedStore = JSON.parse(savedModelProviderStore);
          const providers = Array.isArray(parsedStore?.providers)
            ? parsedStore.providers
            : [];
          if (providers.length > 0) {
            const normalizedRoles = normalizeModelProviderRoles(
              {
                roles: {
                  analysis: {
                    providers,
                    selectedId:
                      typeof parsedStore?.selectedId === "string"
                        ? parsedStore.selectedId
                        : providers[0]?.id,
                  },
                },
              },
              startupMode
            );
            MODEL_CONFIG_ROLE_OPTIONS.forEach(({ id }) => {
              applyLoadedRoleState(id, normalizedRoles[id]);
            });
            hasLoadedModelProvider = true;
          }
        } catch {
          // ignore invalid store cache
        }
      }
    }

    if (!hasLoadedModelProvider) {
      const savedModelProvider = localStorage.getItem("modelProviderConfig");
      if (savedModelProvider) {
        try {
          const parsed = JSON.parse(savedModelProvider);
          const nextConfig = sanitizeModelProviderForStartupMode(parsed, startupMode);
          applyLoadedRoleState("analysis", {
            providers: [nextConfig],
            selectedId: nextConfig.id,
          });
          hasLoadedModelProvider = true;
        } catch {
          // ignore invalid legacy cache
        }
      }
    }

    if (!hasLoadedModelProvider) {
      applyLoadedRoleState("analysis", null);
    }

    if (!savedModelRoleStore) {
      applyLoadedRoleState("vector", null);
      applyLoadedRoleState("parsing", null);
    }

    if (!isLoggedIn) {
      setShowAuthModal(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []); // 仅在挂载时执行一次

  // 用户登录后从后端加载持久化配置（覆盖 localStorage 缓存）
  useEffect(() => {
    if (!isLoggedIn || !currentUser) return;

    void loadKnowledgeConfig({ silent: true });
    void loadYutuRecords();

    (async () => {
      try {
        // 1. 加载模型配置
        const modelRes = await fetch(
          `${API_URLS.CONFIG_MODELS_GET}?username=${currentUser}`
        );
        if (modelRes.ok) {
          const modelData = await modelRes.json();
          const serverDefaultProvider = modelData?.server_default_provider;
          setServerDefaultProviderState({
            baseUrl:
              typeof serverDefaultProvider?.base_url === "string" && serverDefaultProvider.base_url.trim()
                ? serverDefaultProvider.base_url
                : API_CONFIG.AI_API_BASE_URL,
            hasApiKey: Boolean(serverDefaultProvider?.has_api_key),
          });
          const normalizedRoles = normalizeModelProviderRoles(modelData, startupMode);
          MODEL_CONFIG_ROLE_OPTIONS.forEach(({ id }) => {
            const resolved = resolveModelRoleState(normalizedRoles[id], startupMode);
            if (id === "analysis") {
              setModelProviderLibrary(resolved.library);
              setModelProviderConfig(resolved.config);
              setModelHeadersInput(resolved.headersInput);
            } else if (id === "vector") {
              setVectorModelProviderLibrary(resolved.library);
              setVectorModelProviderConfig(resolved.config);
              setVectorModelHeadersInput(resolved.headersInput);
            } else {
              setParsingModelProviderLibrary(resolved.library);
              setParsingModelProviderConfig(resolved.config);
              setParsingModelHeadersInput(resolved.headersInput);
            }
          });

          if (typeof window !== "undefined") {
            const analysisResolved = resolveModelRoleState(normalizedRoles.analysis, startupMode);
            localStorage.setItem("modelProviderConfig", JSON.stringify(analysisResolved.config));
            localStorage.setItem(
              MODEL_PROVIDER_STORE_KEY,
              JSON.stringify({
                selectedId: analysisResolved.config.id,
                providers: analysisResolved.ordered,
              })
            );
            localStorage.setItem(
              MODEL_PROVIDER_ROLES_STORE_KEY,
              JSON.stringify({
                roles: Object.fromEntries(
                  MODEL_CONFIG_ROLE_OPTIONS.map(({ id }) => {
                    const resolved = resolveModelRoleState(normalizedRoles[id], startupMode);
                    return [
                      id,
                      {
                        selectedId: resolved.config.id,
                        providers: resolved.ordered,
                      },
                    ];
                  })
                ),
              })
            );
          }
        } else {
          setServerDefaultProviderState({
            baseUrl: API_CONFIG.AI_API_BASE_URL,
            hasApiKey: false,
          });
        }

        // 2. 加载数据库配置与数据源选择状态
        const applyDbSettings = (typeValue: unknown, configValue: unknown) => {
          const normalizedType = normalizeDbTypeForRequest(String(typeValue || "mysql"));
          handleDbTypeChange(normalizedType);
          if (configValue && typeof configValue === "object") {
            setDbConfig((prev) => {
              const merged = { ...prev, ...(configValue as Record<string, unknown>) };
              const nextPort = String(merged.port || "").trim();
              return {
                ...merged,
                port: nextPort || getDefaultPortForDbType(normalizedType),
              } as typeof prev;
            });
          }
        };

        const resetDbSettings = () => {
          handleDbTypeChange("mysql");
          setDbConfig({
            host: "localhost",
            port: getDefaultPortForDbType("mysql"),
            user: "root",
            password: "",
            database: "",
            properties: "",
            region: "",
          });
        };

        const restoreDataSourceSelection = (connections: SavedDatabaseConnection[]) => {
          if (typeof window === "undefined") {
            setSelectedDbSourceIds([]);
            setDataSourceSelection({ selectedDbSourceIds: [], allowFilesOnly: false, generateContext: false });
            setSourceSelectionExplicit(false);
            return;
          }

          const selectionKey = getUserDataSourceSelectionStorageKey(currentUser);
          const selectionRaw = localStorage.getItem(selectionKey);
          let storedSelection: DataSourceSelectionState | null = null;

          if (selectionRaw) {
            try {
              const parsed = JSON.parse(selectionRaw);
              if (parsed && typeof parsed === "object") {
                const parsedIds = Array.isArray(parsed.selectedDbSourceIds)
                  ? parsed.selectedDbSourceIds.map((item: unknown) => String(item || "").trim()).filter(Boolean)
                  : [];
                storedSelection = {
                  selectedDbSourceIds: parsedIds,
                  allowFilesOnly: Boolean(parsed.allowFilesOnly),
                  generateContext: false,
                };
              }
            } catch {
              // ignore invalid storage payload
            }
          }

          const availableIds = new Set(connections.map((item) => item.id));
          const restoredIds = (storedSelection?.selectedDbSourceIds || []).filter((id) => availableIds.has(id));

          setSelectedDbSourceIds(restoredIds);
          setDataSourceSelection({
            selectedDbSourceIds: restoredIds,
            allowFilesOnly: Boolean(storedSelection?.allowFilesOnly),
            generateContext: false,
          });
          setSourceSelectionExplicit(restoredIds.length > 0 || Boolean(storedSelection?.allowFilesOnly));
        };

        const clearLocalDbSettingsCache = () => {
          if (typeof window === "undefined") {
            return;
          }

          const scopedKey = getUserDbSettingsStorageKey(currentUser);
          const selectionKey = getUserDataSourceSelectionStorageKey(currentUser);
          localStorage.removeItem(scopedKey);
          localStorage.removeItem(selectionKey);
          localStorage.removeItem(LEGACY_DB_SETTINGS_STORE_KEY);
        };

        let dbLoadedFromBackend = false;
        const dbRes = await fetch(
          `${API_URLS.CONFIG_DATABASES_GET}?username=${currentUser}`
        );
        if (dbRes.ok) {
          const dbData = await dbRes.json();
          const normalizedConnections = normalizeSavedDbConnections(dbData.connections);
          setSavedDbConnections(normalizedConnections);
          restoreDataSourceSelection(normalizedConnections);

          if (normalizedConnections.length > 0) {
            const preferred = normalizedConnections[0];
            applyDbSettings(preferred.dbType, preferred.config);
            dbLoadedFromBackend = true;

            if (typeof window !== "undefined") {
              localStorage.setItem(
                getUserDbSettingsStorageKey(currentUser),
                JSON.stringify({
                  dbType: preferred.dbType,
                  dbConfig: preferred.config,
                })
              );
            }
          } else {
            clearLocalDbSettingsCache();
          }
        }

        if (!dbLoadedFromBackend && typeof window !== "undefined") {
          const scopedKey = getUserDbSettingsStorageKey(currentUser);
          let savedDbSettings = localStorage.getItem(scopedKey);

          // 兼容旧版单 key 缓存：迁移到当前用户维度
          if (!savedDbSettings) {
            const legacy = localStorage.getItem(LEGACY_DB_SETTINGS_STORE_KEY);
            if (legacy) {
              savedDbSettings = legacy;
              localStorage.setItem(scopedKey, legacy);
            }
          }

          if (savedDbSettings) {
            try {
              const parsed = JSON.parse(savedDbSettings);
              applyDbSettings(parsed?.dbType, parsed?.dbConfig);

              const fallbackType = normalizeDbTypeForRequest(String(parsed?.dbType || "mysql"));
              const fallbackConfig = parsed?.dbConfig && typeof parsed.dbConfig === "object"
                ? (parsed.dbConfig as Record<string, unknown>)
                : {};
              const fallbackConnection = normalizeSavedDbConnections([
                {
                  id: buildDatabaseConnectionId(fallbackType, fallbackConfig),
                  dbType: fallbackType,
                  config: fallbackConfig,
                },
              ]);
              setSavedDbConnections(fallbackConnection);
              restoreDataSourceSelection(fallbackConnection);
            } catch {
              // ignore invalid per-user db settings cache
              resetDbSettings();
              setSavedDbConnections([]);
              setSelectedDbSourceIds([]);
            }
          } else {
            resetDbSettings();
            setSavedDbConnections([]);
            setSelectedDbSourceIds([]);
          }
        }

        // 3. 加载知识库配置
        const kbRes = await fetch(
          `${API_URLS.CONFIG_KNOWLEDGE_GET}?username=${currentUser}`
        );
        if (kbRes.ok) {
          const kbData = await kbRes.json();
          const settings = kbData.settings || {};
          if (typeof settings.knowledge_base_enabled === "boolean") {
            setKnowledgeBaseEnabled(settings.knowledge_base_enabled);
          }
          if (settings.internal_preferences) {
            const prefs = settings.internal_preferences;
            if (prefs.preferred_view) setKnowledgePreferredView(prefs.preferred_view);
            if (typeof prefs.show_hints === "boolean") setShowKnowledgeHints(prefs.show_hints);
            if (typeof prefs.auto_open_yutu_after_analysis === "boolean") setAutoOpenYutuAfterAnalysis(prefs.auto_open_yutu_after_analysis);
          }
        }
      } catch (e) {
        console.warn("Failed to load user configs from backend:", e);
      }
    })();
  }, [isLoggedIn, currentUser, loadKnowledgeConfig, loadYutuRecords]);

  useEffect(() => {
    if (!savedDbConnections.length) {
      if (selectedDbSourceIds.length > 0) {
        setSelectedDbSourceIds([]);
      }
      setDataSourceSelection((prev) => {
        if (prev.selectedDbSourceIds.length === 0 && !prev.allowFilesOnly) {
          return prev;
        }
        return {
          selectedDbSourceIds: [],
          allowFilesOnly: false,
          generateContext: prev.generateContext,
        };
      });
      setSourceSelectionExplicit(false);
      return;
    }

    const validIds = new Set(savedDbConnections.map((item) => item.id));
    const sanitizedIds = selectedDbSourceIds.filter((id) => validIds.has(id));
    if (!areSameStringArrays(selectedDbSourceIds, sanitizedIds)) {
      setSelectedDbSourceIds(sanitizedIds);
    }
    setDataSourceSelection((prev) => {
      if (areSameStringArrays(prev.selectedDbSourceIds, sanitizedIds)) {
        return prev;
      }
      return {
        ...prev,
        selectedDbSourceIds: sanitizedIds,
      };
    });
  }, [savedDbConnections, selectedDbSourceIds]);

  useEffect(() => {
    if (isLoggedIn) {
      return;
    }
    setWorkspaceFiles([]);
    setWorkspaceTree(null);
    setAttachments([]);
  }, [isLoggedIn, setAttachments, setWorkspaceFiles, setWorkspaceTree]);

  useEffect(() => {
    if (typeof window === "undefined" || !currentUser) {
      return;
    }
    localStorage.setItem(
      getUserDataSourceSelectionStorageKey(currentUser),
      JSON.stringify({
        selectedDbSourceIds: dataSourceSelection.selectedDbSourceIds,
        allowFilesOnly: dataSourceSelection.allowFilesOnly,
        generateContext: dataSourceSelection.generateContext,
      })
    );
  }, [currentUser, dataSourceSelection]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    localStorage.setItem(
      "knowledgeSettings",
      JSON.stringify({
        preferredView: knowledgePreferredView,
        showKnowledgeHints,
        autoOpenYutuAfterAnalysis,
      })
    );
  }, [knowledgePreferredView, showKnowledgeHints, autoOpenYutuAfterAnalysis]);

  // 仅把当前运行时配置写入 localStorage 兜底恢复；
  // 刻意不再把当前配置自动合并进已保存列表——列表条目只能由显式「保存当前模型 / 另存为」产生。
  useEffect(() => {
    if (typeof window === "undefined") return;
    localStorage.setItem(
      "modelProviderConfig",
      JSON.stringify(normalizeModelProviderEntry(modelProviderConfig))
    );
  }, [modelProviderConfig]);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const buildRolePayload = (
      config: ModelProviderConfig,
      library: Record<string, ModelProviderConfig>
    ) => {
      const normalizedCurrent = normalizeModelProviderEntry(config);
      const providers = orderModelProviders(library);
      return {
        selectedId: library[normalizedCurrent.id] ? normalizedCurrent.id : providers[0]?.id || "",
        config: normalizedCurrent,
        providers,
      };
    };

    localStorage.setItem(
      MODEL_PROVIDER_ROLES_STORE_KEY,
      JSON.stringify({
        roles: {
          analysis: buildRolePayload(modelProviderConfig, modelProviderLibrary),
          vector: buildRolePayload(vectorModelProviderConfig, vectorModelProviderLibrary),
          parsing: buildRolePayload(parsingModelProviderConfig, parsingModelProviderLibrary),
        },
      })
    );
  }, [
    modelProviderConfig,
    modelProviderLibrary,
    parsingModelProviderConfig,
    parsingModelProviderLibrary,
    vectorModelProviderConfig,
    vectorModelProviderLibrary,
  ]);

  useEffect(() => {
    setAvailableModels([]);
    setModelTestStatus({
      status: "never_tested",
      message: "模型配置已变更，请重新获取模型名称",
      testedAt: null,
    });
  }, [
    modelProviderConfig.providerType,
    modelProviderConfig.baseUrl,
    modelProviderConfig.apiKey,
    modelProviderConfig.headers,
  ]);

  useEffect(() => {
    setVectorAvailableModels([]);
    setVectorModelTestStatus({
      status: "never_tested",
      message: "模型配置已变更，请重新获取模型名称",
      testedAt: null,
    });
  }, [
    vectorModelProviderConfig.providerType,
    vectorModelProviderConfig.baseUrl,
    vectorModelProviderConfig.apiKey,
    vectorModelProviderConfig.headers,
  ]);

  useEffect(() => {
    setParsingAvailableModels([]);
    setParsingModelTestStatus({
      status: "never_tested",
      message: "模型配置已变更，请重新获取模型名称",
      testedAt: null,
    });
  }, [
    parsingModelProviderConfig.providerType,
    parsingModelProviderConfig.baseUrl,
    parsingModelProviderConfig.apiKey,
    parsingModelProviderConfig.headers,
  ]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    localStorage.setItem("reportTypes", JSON.stringify(reportTypes));
  }, [reportTypes]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    localStorage.setItem(ANALYSIS_LANGUAGE_STORE_KEY, analysisLanguage);
  }, [analysisLanguage]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    localStorage.setItem(LEFT_PANEL_DOCKED_STORE_KEY, String(isLeftPanelDocked));
  }, [isLeftPanelDocked]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    localStorage.setItem(
      RIGHT_PANEL_DOCKED_STORE_KEY,
      String(isRightPanelDocked)
    );
  }, [isRightPanelDocked]);

  useEffect(() => {
    if (analysisMode !== "interactive") {
      setShowTaskTreeDialog(false);
      setTaskTreeData(null);
      setSelectedTasks(new Set());
    }
  }, [analysisMode]);

  useEffect(() => {
    if (showAuthModal) {
      loadRegisteredUsers();
    }
  }, [showAuthModal, loadRegisteredUsers]);

  useEffect(() => {
    const id = setInterval(() => {
      // 智能轮询：仅在页面可见且未上传时轮询
      const isVisible =
        typeof document !== "undefined" && document.visibilityState === "visible";
      if (!isUploading && isVisible) {
        loadWorkspaceTree();
        loadWorkspaceFiles();
      }
    }, 4000);
    return () => clearInterval(id);
  }, [isUploading, sessionId, currentUser, loadWorkspaceTree, loadWorkspaceFiles]);

  // 移动：将工作区内的文件/文件夹移动到指定目录（空字符串表示根目录）
  const moveToDir = async (srcPath: string, dstDir: string) => {
    try {
      const url = `${API_CONFIG.BACKEND_BASE_URL
        }/workspace/move?src=${encodeURIComponent(
          srcPath
        )}&dst_dir=${encodeURIComponent(dstDir)}&session_id=${encodeURIComponent(
          sessionId
        )}&username=${currentUser || "default"}`;
      const res = await fetch(url, { method: "POST" });
      if (res.ok) {
        await loadWorkspaceTree();
        await loadWorkspaceFiles();
      }
    } catch (e) {
      console.error("move to dir error", e);
    }
  };

  const uploadToDir = async (dirPath: string, files: FileList | File[]) => {
    try {
      setIsUploading(true);
      const form = new FormData();
      const arr: File[] = Array.from(files as File[]);
      arr.forEach((f) => form.append("files", f));
      const url = `${API_URLS.WORKSPACE_UPLOAD_TO}?dir=${encodeURIComponent(
        dirPath || ""
      )}&session_id=${encodeURIComponent(sessionId)}&username=${currentUser || "default"}`;
      await fetch(url, { method: "POST", body: form });
      await loadWorkspaceTree();
      await loadWorkspaceFiles();
      setUploadMsg(`上传成功 ${arr.length} 个文件`);
      setTimeout(() => setUploadMsg(""), 2000);
    } catch (e) {
      console.error("upload to dir error", e);
      setUploadMsg("上传失败");
      setTimeout(() => setUploadMsg(""), 2500);
    }
    setIsUploading(false);
  };

  const importUserWorkspaceFiles = async (entries: UserWorkspaceEntry[]) => {
    if (isTyping) throw new Error("请等待当前回复结束后导入文件。");
    if (!entries.length || entries.length > 20) throw new Error("每次请选择1至20个文件。");
    const scope = `${currentUser}:${sessionId}`;
    const controller = new AbortController();
    importControllerRef.current?.abort();
    importControllerRef.current = controller;
    setIsUploading(true);
    try {
      const form = new FormData();
      entries.forEach(entry => form.append("files", entry.file));
      form.append("paths", JSON.stringify(entries.map(entry => entry.relativePath)));
      form.append("session_id", sessionId);
      const response = await fetch("/v1/user-workspace/import", { method: "POST", body: form, headers: getAnalysisHistoryAuthHeaders(), signal: controller.signal });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "文件导入失败，请检查大小、格式与目录权限。");
      if (controller.signal.aborted || analysisScopeRef.current !== scope) return;
      const files = result.files as { path: string; text_path?: string }[];
      const references = files.map(file => file.text_path ? `${file.path}（文字副本：${file.text_path}）` : file.path);
      setInputValue(value => `${value}${value ? "\n\n" : ""}已导入的工作空间文件：\n${references.join("\n")}\n请按我的要求使用这些资料：`);
      await loadWorkspaceFiles();
      await loadWorkspaceTree();
      if (result.warnings?.length) toast({ description: result.warnings.join("；"), variant: "destructive" });
      else toast({ description: `已导入${files.length}个文件工作副本，原始目录未修改。` });
    } finally {
      if (importControllerRef.current === controller) { importControllerRef.current = null; setIsUploading(false); }
    }
  };

  const openNode = async (node: WorkspaceNode) => {
    if (node.is_dir) return;
    const ext = (node.extension || "").replace(/^\./, "").toLowerCase();
    const correctedUrl = normalizeWorkspaceFileUrl(node.download_url || "");
    const mapped: WorkspaceFile = {
      name: node.name,
      size: node.size || 0,
      extension: ext,
      icon: node.icon || "",
      download_url: correctedUrl,
      preview_url: correctedUrl,
    };
    openPreview(mapped);
  };

  const onContextMenu = (e: React.MouseEvent, node: WorkspaceNode) => {
    e.preventDefault();
    setContextTarget(node);
    setContextPos({ x: e.clientX, y: e.clientY });
  };

  const closeContext = () => {
    setContextPos(null);
    setContextTarget(null);
  };

  const workspaceOutputFiles = useMemo(() => {
    const items: WorkspaceOutputFile[] = [];

    const visit = (
      node: WorkspaceNode,
      parentGenerated = false,
      parentConverted = false
    ) => {
      const normalizedPath = String(node.path || "").replace(/^\/+|\/+$/g, "");
      const isConverted =
        parentConverted ||
        Boolean(node.is_converted) ||
        isConvertedWorkspacePath(normalizedPath);

      if (isConverted) {
        return;
      }

      const isGenerated =
        parentGenerated ||
        Boolean(node.is_generated) ||
        normalizedPath === "generated" ||
        normalizedPath.startsWith("generated/");

      if (node.is_dir) {
        node.children?.forEach((child) =>
          visit(child as WorkspaceNode, isGenerated, isConverted)
        );
        return;
      }

      const name = String(node.name || "").trim();
      if (!name || name.startsWith(".")) {
        return;
      }

      const extension = normalizeWorkspaceExtension(name, node.extension);
      items.push({
        name,
        size: node.size || 0,
        extension,
        icon: node.icon || "",
        download_url: node.download_url || "",
        preview_url: node.download_url || "",
        path: normalizedPath || name,
        category: getWorkspaceOutputCategory(
          name,
          normalizedPath || name,
          extension
        ),
        isGenerated,
      });
    };

    if (workspaceTree) {
      visit(workspaceTree as WorkspaceNode);
    }

    return items.sort((left, right) => {
      const leftCategoryIndex = OUTPUT_CATEGORY_ORDER.indexOf(left.category);
      const rightCategoryIndex = OUTPUT_CATEGORY_ORDER.indexOf(right.category);
      if (leftCategoryIndex !== rightCategoryIndex) {
        return leftCategoryIndex - rightCategoryIndex;
      }
      if (left.isGenerated !== right.isGenerated) {
        return left.isGenerated ? -1 : 1;
      }
      return left.path.localeCompare(right.path, "zh-CN", {
        numeric: true,
        sensitivity: "base",
      });
    });
  }, [workspaceTree]);

  const workspaceOutputFilesByCategory = useMemo(() => {
    const grouped: Record<OutputCategoryId, WorkspaceOutputFile[]> = {
      reports: [],
      charts: [],
      data: [],
      context: [],
      other: [],
    };

    workspaceOutputFiles.forEach((file) => {
      grouped[file.category].push(file);
    });

    return grouped;
  }, [workspaceOutputFiles]);

  const activeWorkspaceOutputFiles =
    workspaceOutputFilesByCategory[activeWorkspaceOutputCategory];

  useEffect(() => {
    if (workspaceOutputFilesByCategory[activeWorkspaceOutputCategory].length) {
      return;
    }

    const fallbackCategory =
      OUTPUT_CATEGORY_ORDER.find(
        (category) => workspaceOutputFilesByCategory[category].length > 0
      ) || "reports";

    if (fallbackCategory !== activeWorkspaceOutputCategory) {
      setActiveWorkspaceOutputCategory(fallbackCategory);
    }
  }, [activeWorkspaceOutputCategory, workspaceOutputFilesByCategory]);

  const toWorkspaceNodeFromOutput = (
    file: WorkspaceOutputFile
  ): WorkspaceNode => ({
    name: file.name,
    path: file.path,
    is_dir: false,
    size: file.size,
    extension: file.extension,
    icon: file.icon,
    download_url: file.download_url,
    is_generated: file.isGenerated,
  });

  const clearWorkspace = async () => {
    if (!sessionId) return;
    suppressWorkspaceRefreshCount.current += 1;
    try {
      const response = await fetch(
        `${API_URLS.WORKSPACE_CLEAR}?session_id=${sessionId}&username=${currentUser || "default"}`,
        {
          method: "DELETE",
        }
      );
      if (response.ok) {
        setWorkspaceFiles([]);
        await loadWorkspaceTree();
        await loadWorkspaceFiles();
        toast({
          description: "工作区已清空",
        });
      }
    } catch (error) {
      console.error("Failed to clear workspace:", error);
      toast({
        description: "清空失败",
        variant: "destructive",
      });
    } finally {
      suppressWorkspaceRefreshCount.current -= 1;
    }
  };

  const copyToClipboard = async (text: string): Promise<boolean> => {
    try {
      // 优先使用安全的 Clipboard API
      if (
        typeof navigator !== "undefined" &&
        (navigator as any).clipboard &&
        typeof (navigator as any).clipboard.writeText === "function"
      ) {
        await (navigator as any).clipboard.writeText(text);
        return true;
      }
    } catch (e) {
      // 继续尝试后备方案
    }
    try {
      // 后备方案：隐形 textarea + execCommand
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      textarea.style.pointerEvents = "none";
      document.body.appendChild(textarea);
      textarea.focus();
      textarea.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(textarea);
      return ok;
    } catch (e) {
      return false;
    }
  };

  const extractCode = (content: string): string => {
    const codeBlockMatch = content.match(/```(?:python)?\n?([\s\S]*?)```/);
    return codeBlockMatch ? codeBlockMatch[1].trim() : content;
  };

  const guessLanguageByExtension = (ext: string): string => {
    const e = ext.toLowerCase();
    const map: Record<string, string> = {
      js: "javascript",
      jsx: "jsx",
      ts: "typescript",
      tsx: "tsx",
      json: "json",
      py: "python",
      md: "markdown",
      html: "html",
      css: "css",
      sh: "bash",
      yml: "yaml",
      yaml: "yaml",
      csv: "csv",
      txt: "text",
      go: "go",
      rs: "rust",
      java: "java",
      php: "php",
      sql: "sql",
    };
    return map[e] || "text";
  };

  const normalizeToLocalFileUrl = (rawUrl: string): string =>
    normalizeArtifactUrl(rawUrl, API_CONFIG.FILE_SERVER_BASE || "/workspace-files",
      typeof window !== "undefined" ? window.location.origin : "http://localhost");

  const normalizeWorkspaceFileUrl = normalizeToLocalFileUrl;
  const fileFetchTarget = (target: string): string => workspaceFetchUrl(
    target, window.location.origin, API_CONFIG.BACKEND_BASE_URL);

  const openPreview = async (file: WorkspaceFile) => {
    const request = ++previewRequestRef.current;
    const isCurrentPreview = () => request === previewRequestRef.current;
    const resolvedDownloadUrl = normalizeWorkspaceFileUrl(
      file.download_url || ""
    );
    const resolvedPreviewUrl = normalizeWorkspaceFileUrl(
      file.preview_url || file.download_url || ""
    );
    setPreviewTitle(file.name);
    setPreviewDownloadUrl(resolvedDownloadUrl);
    setIsPreviewOpen(true);
    setPreviewLoading(true);

    const ext = normalizeWorkspaceExtension(file.name, file.extension);
    if (isOfficePreview(ext)) {
      setPreviewType("office");
      setPreviewContent(resolvedDownloadUrl);
      setPreviewLoading(false);
      return;
    }
    if (["png", "jpg", "jpeg", "gif", "svg", "webp"].includes(ext)) {
      setPreviewType("image");
      setPreviewContent(resolvedPreviewUrl);
      setPreviewLoading(false);
      return;
    }
    if (ext === "pdf") {
      setPreviewType("pdf");
      setPreviewContent(resolvedPreviewUrl);
      setPreviewLoading(false);
      return;
    }

    try {
      if (ext === "parquet") {
        const params = new URLSearchParams({
          session_id: sessionId,
          path: datasetRelativePath(resolvedDownloadUrl, sessionId),
        });
        const response = await fetch(`/v1/datasets/preview?${params}`, {
          headers: getAnalysisHistoryAuthHeaders(),
        });
        if (!response.ok) throw new Error("数据集预览失败，请检查会话权限及本地 Parquet 组件");
        const preview = await response.json();
        if (!isCurrentPreview()) return;
        setPreviewType("dataset");
        setPreviewContent(JSON.stringify(preview, null, 2));
        return;
      }
      const target = resolvedPreviewUrl;
      // 通过后端代理以避免 CORS
      const res = await fetch(
        fileFetchTarget(target)
      );
      if (!isCurrentPreview()) return;
      const contentType = res.headers.get("content-type") || "";
      if (!res.ok) throw new Error("failed to fetch preview");
      if (
        contentType.startsWith("text/") ||
        contentType.includes("json") ||
        contentType.includes("xml")
      ) {
        const text = await res.text();
        if (!isCurrentPreview()) return;
        setPreviewType("text");
        setPreviewContent(text);
      } else {
        // 非文本直接提示下载/打开
        setPreviewType("binary");
        setPreviewContent(resolvedDownloadUrl);
      }
    } catch (e) {
      if (!isCurrentPreview()) return;
      setPreviewType(ext === "parquet" ? "dataset" : "binary");
      setPreviewContent(ext === "parquet"
        ? "数据集预览暂不可用。请检查当前会话权限、文件路径及服务端本地 Parquet 组件；仍可下载原文件。"
        : resolvedDownloadUrl);
    } finally {
      if (isCurrentPreview()) setPreviewLoading(false);
    }
  };

  useEffect(() => {
    if (isPreviewOpen && !previewLoading && previewScrollRef.current) {
      previewScrollRef.current.scrollTop = 0;
    }
  }, [isPreviewOpen, previewLoading, previewType, previewContent]);

  const handleDownload = async () => {
    try {
      if (previewType === "text" && typeof previewContent === "string") {
        const blob = new Blob([previewContent], {
          type: "text/plain;charset=utf-8",
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = previewTitle || "file.txt";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        return;
      }

      const target = normalizeWorkspaceFileUrl(
        String(previewDownloadUrl || previewContent || "")
      );
      const res = await fetch(
        fileFetchTarget(target)
      );
      if (!res.ok) throw new Error("download failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = previewTitle || "download";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      const url = normalizeWorkspaceFileUrl(
        String(previewDownloadUrl || previewContent || "")
      );
      window.open(url, "_blank");
    }
  };

  const downloadFileByUrl = async (fileName: string, rawUrl: string) => {
    try {
      const target = normalizeWorkspaceFileUrl(rawUrl);
      const res = await fetch(
        fileFetchTarget(target)
      );
      if (!res.ok) throw new Error("download failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fileName || "download";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      const fallbackUrl = normalizeWorkspaceFileUrl(rawUrl);
      window.open(fallbackUrl, "_blank");
    }
  };

  const downloadWorkspaceOutputsZip = async () => {
    if (workspaceOutputFiles.length < 2 || isDownloadingOutputsZip) {
      return;
    }

    setIsDownloadingOutputsZip(true);
    try {
      const zipTree: Zippable = {};

      const assignZipEntry = (rawPath: string, data: Uint8Array) => {
        const normalizedPath = String(rawPath || "output")
          .split("/")
          .filter(Boolean)
          .map((segment) => {
            const sanitized = segment
              .replace(/[<>:"\\|?*\u0000-\u001f]/g, "_")
              .trim();
            return sanitized || "file";
          });

        if (!normalizedPath.length) {
          normalizedPath.push("output");
        }

        let cursor: Zippable = zipTree;
        for (let index = 0; index < normalizedPath.length - 1; index += 1) {
          const segment = normalizedPath[index];
          const existing = cursor[segment];

          if (!existing || existing instanceof Uint8Array) {
            cursor[segment] = {} as Zippable;
          }

          cursor = cursor[segment] as Zippable;
        }

        const rawFileName =
          normalizedPath[normalizedPath.length - 1] || "output.bin";
        let fileName = rawFileName;
        let counter = 1;
        while (fileName in cursor) {
          const dotIndex = rawFileName.lastIndexOf(".");
          if (dotIndex > 0) {
            fileName = `${rawFileName.slice(0, dotIndex)} (${counter})${rawFileName.slice(dotIndex)}`;
          } else {
            fileName = `${rawFileName} (${counter})`;
          }
          counter += 1;
        }

        cursor[fileName] = data;
      };

      await Promise.all(
        workspaceOutputFiles.map(async (file) => {
          const normalized = normalizeToLocalFileUrl(file.download_url);
          const target = normalized;
          const res = await fetch(
            fileFetchTarget(target)
          );
          if (!res.ok) {
            throw new Error(`download failed: ${file.name}`);
          }
          const buffer = new Uint8Array(await res.arrayBuffer());
          assignZipEntry(file.path || file.name, buffer);
        })
      );

      const archive = zipSync(zipTree, { level: 6 });
      const archiveBytes = new Uint8Array(archive.byteLength);
      archiveBytes.set(archive);
      const blob = new Blob([archiveBytes.buffer], {
        type: "application/zip",
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      const stamp = new Date().toISOString().slice(0, 10);
      anchor.href = url;
      anchor.download = `观雨出口_输出文件_${stamp}.zip`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);

      toast({
        description: `已打包 ${workspaceOutputFiles.length} 个输出文件。`,
      });
    } catch (error) {
      console.error("zip download failed", error);
      toast({
        description: "ZIP 下载失败，请稍后重试。",
        variant: "destructive",
      });
    } finally {
      setIsDownloadingOutputsZip(false);
    }
  };

  const executeCode = async () => {
    setIsExecutingCode(true);
    try {
      const response = await fetch(API_URLS.EXECUTE_CODE, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          code: codeEditorContent,
          session_id: sessionId,
          username: currentUser || "default",
        }),
      });

      if (response.ok) {
        const data = await response.json();
        setCodeExecutionResult(data.result);
        await loadWorkspaceFiles(); // Refresh file list after execution
      } else {
        setCodeExecutionResult("Error: Failed to execute code");
      }
    } catch (error) {
      setCodeExecutionResult(`Error: ${error}`);
    } finally {
      setIsExecutingCode(false);
    }
  };

  const renderMarkdownContent = useCallback((
    content: string,
    options?: { withinSection?: boolean }
  ) => {
    const withinSection = options?.withinSection ?? false;
    // 先处理代码块，将其分离出来
    const parts = content.split(/(```[\w]*\n[\s\S]*?```)/g);

    return (
      <div className="prose prose-sm max-w-none dark:prose-invert break-words [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5">
        {parts.map((part, index) => {
          // 检查是否是代码块
          const codeBlockMatch = part.match(/```(\w+)?\n([\s\S]*?)```/);
          if (codeBlockMatch) {
            const [, language, code] = codeBlockMatch;
            return (
              <CodeBlockView
                key={index}
                language={language || "python"}
                code={code}
                showHeader={!withinSection}
                isDarkMode={isDarkMode}
                onEdit={(c) => {
                  setCodeEditorContent(c);
                  setSelectedCodeSection(c);
                  setShowCodeEditor(true);
                }}
              />
            );
          }

          // 处理普通 markdown 内容
          const normalizedMarkdownPart = normalizeReportDisplayMarkdown(part);
          if (normalizedMarkdownPart.trim()) {
            return (
              <ReactMarkdown
                key={index}
                remarkPlugins={[remarkGfm]}
                components={{
                  code: ({ children, ...props }: any) => (
                    <code
                      className="bg-gray-100 dark:bg-gray-800 px-1 py-0.5 rounded text-sm font-mono"
                      {...props}
                    >
                      {children}
                    </code>
                  ),
                  h1: ({ children }) => (
                    <h1 className="text-2xl font-bold mt-4 mb-2">{children}</h1>
                  ),
                  h2: ({ children }) => (
                    <h2 className="text-xl font-semibold mt-4 mb-2">
                      {children}
                    </h2>
                  ),
                  h3: ({ children }) => (
                    <h3 className="text-lg font-semibold mt-4 mb-2">
                      {children}
                    </h3>
                  ),
                  a: ({ href, children }) => {
                    const corrected = normalizeWorkspaceFileUrl(
                      String(href || "")
                    );
                    const proxied = `${API_CONFIG.BACKEND_BASE_URL
                      }/proxy?url=${encodeURIComponent(corrected)}`;
                    return (
                      <a
                        href={proxied}
                        className="text-blue-600 dark:text-blue-400 hover:text-blue-800 dark:hover:text-blue-300 underline"
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        {children}
                      </a>
                    );
                  },
                  img: ({ src, alt }: any) => {
                    const correctedSrc = normalizeWorkspaceFileUrl(src || "");
                    const proxiedSrc = `${API_CONFIG.BACKEND_BASE_URL
                      }/proxy?url=${encodeURIComponent(correctedSrc)}`;
                    return (
                      <img
                        src={proxiedSrc}
                        alt={alt || ""}
                        className="max-w-full h-auto rounded-lg my-2"
                      />
                    );
                  },
                  ol: ({ children }) => (
                    <ol className="list-decimal pl-5 space-y-1">{children}</ol>
                  ),
                  ul: ({ children }) => (
                    <ul className="list-disc pl-5 space-y-1">{children}</ul>
                  ),
                }}
              >
                {normalizedMarkdownPart}
              </ReactMarkdown>
            );
          }

          return null;
        })}
      </div>
    );
  }, [isDarkMode]);

  const renderSectionContent = useCallback(
    (content: string) => {
      return renderMarkdownContent(content, { withinSection: true });
    },
    [renderMarkdownContent]
  );

  const renderExecuteSectionContent = useCallback(
    (content: string, isComplete: boolean) => {
      const summary = parseMarketplaceExecutionSummary(content);
      const detailContent = summary?.detailContent ?? content;

      return (
        <div className="space-y-3">
          {summary ? <MarketplaceExecutionCard summary={summary} /> : null}
          {detailContent.trim() ? (
            isComplete ? (
              <div className="markdown-content">{renderSectionContent(detailContent)}</div>
            ) : (
              <pre className="m-0 text-xs overflow-x-auto whitespace-pre-wrap font-mono">
                {detailContent}
              </pre>
            )
          ) : null}
        </div>
      );
    },
    [renderSectionContent]
  );

  // 解析 Markdown 中的文件/图片链接，返回用于卡片渲染的数据
  const parseGeneratedFiles = (
    content: string
  ): Array<{ name: string; url: string; isImage: boolean }> => {
    const result: { name: string; url: string; isImage: boolean }[] = [];
    let m: RegExpExecArray | null;
    // 1) 列表形如: - [name](url)
    const linkRe = /\- \[(.*?)\]\((.*?)\)/g;
    while ((m = linkRe.exec(content)) !== null) {
      const name = m[1];
      const url = normalizeToLocalFileUrl(m[2]);
      const isImage = /\.(png|jpg|jpeg|gif|webp|svg)(\?.*)?$/i.test(url);
      result.push({ name, url, isImage });
    }
    // 2) 图片 Markdown: ![name](url)
    const imgRe = /!\[(.*?)\]\((.*?)\)/g;
    while ((m = imgRe.exec(content)) !== null) {
      const name = m[1];
      const url = normalizeToLocalFileUrl(m[2]);
      result.push({ name, url, isImage: true });
    }
    // 3) 兜底：文中出现的裸链接
    const urlRe = /(https?:\/\/[^\s)]+)/g;
    while ((m = urlRe.exec(content)) !== null) {
      const url = normalizeToLocalFileUrl(m[1]);
      const isImage = /\.(png|jpg|jpeg|gif|webp|svg)(\?.*)?$/i.test(url);
      if (isImage)
        result.push({ name: url.split("/")?.pop() || "image", url, isImage });
    }
    // 去重同 url
    const seen = new Set<string>();
    return result.filter((f) =>
      seen.has(f.url) ? false : (seen.add(f.url), true)
    );
  };

  // 提取消息中的所有步骤
  const extractSections = (content: string, messageIndex?: number) => {
    const sectionConfigs = {
      Analyze: { icon: "🔍", color: "bg-blue-500" },
      Understand: { icon: "🧠", color: "bg-cyan-500" },
      Code: { icon: "💻", color: "bg-gray-500" },
      Execute: { icon: "⚡", color: "bg-orange-500" },
      Answer: { icon: "✅", color: "bg-blue-900" },
      File: { icon: "📎", color: "bg-purple-500" },
      TaskTree: { icon: "🌲", color: "bg-amber-500" },
      DataDictionary: { icon: "📚", color: "bg-amber-500" },
    };

    const allMatches: Array<{
      type: keyof typeof sectionConfigs;
      position: number;
      isComplete: boolean;
    }> = [];

    const openRe = /<(Analyze|Understand|Code|Execute|Answer|File|TaskTree|DataDictionary)>/gi;
    let match: RegExpExecArray | null;
    while ((match = openRe.exec(content)) !== null) {
      const rawType = (match[1] || "") as keyof typeof sectionConfigs;
      const closeRe = new RegExp(`</${rawType}>`, "i");
      const afterOpen = match.index + match[0].length;
      const closeMatch = closeRe.exec(content.slice(afterOpen));
      const closeEnd = closeMatch
        ? afterOpen + closeMatch.index + closeMatch[0].length
        : content.length;
      allMatches.push({
        type: rawType,
        position: match.index,
        isComplete: Boolean(closeMatch),
      });
      openRe.lastIndex = closeEnd;
    }

    return allMatches.map((m, index) => ({
      type: m.type,
      sectionKey:
        messageIndex !== undefined
          ? `msg${messageIndex}-${m.type}-${index}` // 包含消息索引
          : `${m.type}-${index}`, // 兼容旧逻辑
      config: sectionConfigs[m.type],
      isComplete: m.isComplete,
    }));
  };

  const runtimeProgressMilestones = useMemo<RuntimeProgressMilestone[]>(() => {
    const active = isAnalyzing || runtimeAnalysisRun?.status === "running";
    const orderedEvents = [...runtimeAnalysisEvents].sort(
      (left, right) => left.sequence - right.sequence
    );
    const visibleEvents = orderedEvents.filter((event) => {
      const markerText = `${event.stage || ""} ${event.event || ""}`.toLowerCase();
      return !RUNTIME_EVENT_NOISE_MARKERS.some((marker) => markerText.includes(marker));
    });

    const milestones: RuntimeProgressMilestone[] = [];

    visibleEvents.forEach((event) => {
      const stage = String(event.stage || "session").trim().toLowerCase() || "session";
      const stageConfig =
        RUNTIME_STAGE_CONFIG[stage] || {
          label: event.stage || "运行阶段",
          config: { icon: "•", color: "bg-slate-500" },
        };
      const status = String(event.status || "running").trim().toLowerCase() || "running";
      const summary =
        String(event.message || "").trim() ||
        `${stageConfig.label}${status === "completed" ? "已完成" : "进行中"}`;
      const previous = milestones[milestones.length - 1];

      if (previous && previous.stage === stage) {
        previous.summary = summary;
        previous.status = status;
        return;
      }

      milestones.push({
        sectionKey: `runtime-${stage}-${milestones.length}`,
        stage,
        label: stageConfig.label,
        summary,
        status,
        config: stageConfig.config,
        isComplete: false,
      });
    });

    if (milestones.length === 0 && (active || runtimeAnalysisRun)) {
      const stage =
        String(runtimeAnalysisRun?.last_stage || "session").trim().toLowerCase() || "session";
      const stageConfig =
        RUNTIME_STAGE_CONFIG[stage] || {
          label: runtimeAnalysisRun?.last_stage || "会话启动",
          config: { icon: "◎", color: "bg-slate-500" },
        };
      milestones.push({
        sectionKey: `runtime-${stage}-0`,
        stage,
        label: stageConfig.label,
        summary:
          String(runtimeAnalysisRun?.last_message || "").trim() ||
          (active ? "分析任务已启动，正在准备执行路径。" : `${stageConfig.label}已完成`),
        status: String(runtimeAnalysisRun?.status || (active ? "running" : "completed"))
          .trim()
          .toLowerCase(),
        config: stageConfig.config,
        isComplete: !active,
      });
    }

    milestones.forEach((milestone, index) => {
      const hasNext = index < milestones.length - 1;
      const runFinished = runtimeAnalysisRun?.status && runtimeAnalysisRun.status !== "running";
      milestone.isComplete = hasNext || Boolean(runFinished && index === milestones.length - 1);
    });

    return milestones;
  }, [isAnalyzing, runtimeAnalysisEvents, runtimeAnalysisRun]);

  const analysisStepSections = useMemo(() => {
    if (conversationMode === "chat") return [];
    let lastAiMsgIndex = -1;
    let lastAiMsg: Message | null = null;

    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].sender === "ai" && !messages[i].localOnly && messages[i].conversationMode !== "chat") {
        lastAiMsg = messages[i];
        lastAiMsgIndex = i;
        break;
      }
    }

    if (!lastAiMsg || lastAiMsgIndex === -1) return [];
    return extractSections(lastAiMsg.content, lastAiMsgIndex);
  }, [messages, conversationMode]);

  const displayStepSections = useMemo<DisplayStepSection[]>(() => {
    if (conversationMode === "chat") return [];
    const shouldPreferRuntimeSteps =
      runtimeProgressMilestones.length > 0 &&
      analysisStepSections.length === 0;

    if (shouldPreferRuntimeSteps) {
      return runtimeProgressMilestones.map((milestone) => ({
        sectionKey: milestone.sectionKey,
        label: milestone.label,
        config: milestone.config,
        isComplete: milestone.isComplete,
        source: "runtime",
      }));
    }

    return analysisStepSections.map((section) => ({
      sectionKey: section.sectionKey,
      label: section.type,
      config: section.config,
      isComplete: section.isComplete,
      source: "message",
      targetSectionKey: section.sectionKey,
    }));
  }, [analysisStepSections, isAnalyzing, runtimeAnalysisRun?.status, runtimeProgressMilestones, conversationMode]);

  useEffect(() => {
    if (!displayStepSections.length || manualStepNavigationRef.current) return;
    if (displayStepSections[0]?.source === "runtime") {
      const currentRuntimeSection =
        displayStepSections.find((section) => !section.isComplete) ||
        displayStepSections[displayStepSections.length - 1];
      if (!currentRuntimeSection) return;
      setActiveSection((prev) => {
        const stillVisible = displayStepSections.some(
          (section) => section.sectionKey === prev
        );
        if (!stillVisible) return currentRuntimeSection.sectionKey;
        if (isAnalyzing || runtimeAnalysisRun?.status === "running") {
          return currentRuntimeSection.sectionKey;
        }
        return prev || currentRuntimeSection.sectionKey;
      });
      return;
    }
    const completedAnswerSection =
      hasAnalysisCompleted
        ? [...displayStepSections].reverse().find((section) => section.label === "Answer" && section.isComplete)
        : null;
    const currentSection =
      completedAnswerSection ||
      displayStepSections[displayStepSections.length - 1];
    if (!currentSection) return;
    setActiveSection((prev) => {
      const stillVisible = displayStepSections.some((section) => section.sectionKey === prev);
      if (!stillVisible) return currentSection.sectionKey;
      if (isTyping) return currentSection.sectionKey;
      if (completedAnswerSection) return currentSection.sectionKey;
      return prev || currentSection.sectionKey;
    });
  }, [displayStepSections, hasAnalysisCompleted, isAnalyzing, isTyping, runtimeAnalysisRun?.status]);

  // 滚动到指定步骤
  const scrollToSection = (sectionKey: string) => {
    manualStepNavigationRef.current = true;
    stickToBottomRef.current = false;
    if (scrollRafRef.current !== null) {
      cancelAnimationFrame(scrollRafRef.current);
      scrollRafRef.current = null;
    }
    const container = messagesContainerRef.current;
    if (!container) {
      console.warn("Container not found");
      return;
    }

    // 展开目标块（如果它是折叠的）
    setCollapsedSections((prev) => {
      const next = { ...prev };
      // 提取 baseKey（去掉 msg{index}- 前缀）
      const baseKey = sectionKey.replace(/^msg\d+-/, "");

      // 如果该块是折叠的，则展开它（同时更新两种格式的 key）
      if (prev[sectionKey] || prev[baseKey]) {
        next[sectionKey] = false;
        next[baseKey] = false;
        return next;
      }
      return prev;
    });

    // 标记为手动操作，防止自动折叠覆盖
    setManualLocks((prev) => {
      const baseKey = sectionKey.replace(/^msg\d+-/, "");
      return {
        ...prev,
        [sectionKey]: true,
        [baseKey]: true,
      };
    });

    // 使用延迟确保 DOM 已更新和展开动画完成
    setTimeout(() => {
      const element = document.querySelector(
        `[data-section-key="${sectionKey}"]`
      );

      if (!element) {
        console.warn(`Element with key ${sectionKey} not found`);
        return;
      }

      const elementRect = element.getBoundingClientRect();
      const containerRect = container.getBoundingClientRect();
      const scrollTop = container.scrollTop;

      // 计算目标滚动位置（居中显示）
      const targetScroll =
        scrollTop +
        elementRect.top -
        containerRect.top -
        containerRect.height / 2 +
        elementRect.height / 2;

      container.scrollTo({
        top: Math.max(0, targetScroll),
        behavior: "smooth",
      });

      setActiveSection(sectionKey);
    }, 150);
  };

  const updateActiveSectionFromScroll = useCallback(() => {
    if (manualStepNavigationRef.current) return;
    const container = messagesContainerRef.current;
    if (!container) return;

    const sections = document.querySelectorAll("[data-section-key]");
    const containerRect = container.getBoundingClientRect();
    const containerMiddle = containerRect.top + containerRect.height / 2;

    let closestSection = "";
    let closestDistance = Infinity;

    sections.forEach((section) => {
      const rect = section.getBoundingClientRect();
      const sectionMiddle = rect.top + rect.height / 2;
      const distance = Math.abs(sectionMiddle - containerMiddle);

      // 找到离容器中心最近的 section
      if (
        distance < closestDistance &&
        rect.top < containerRect.bottom &&
        rect.bottom > containerRect.top
      ) {
        closestDistance = distance;
        closestSection = (section as HTMLElement).dataset.sectionKey || "";
      }
    });

    if (closestSection) {
      setActiveSection(closestSection);
    }
  }, []);

  // 监听滚动，更新当前激活的步骤（避免 messages 更新时反复解绑/绑定 scroll 事件）
  const activeSectionRafRef = useRef<number | null>(null);
  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;

    const onScroll = () => {
      // 只有用户当前在底部时才自动跟随输出
      const distanceToBottom =
        container.scrollHeight - container.scrollTop - container.clientHeight;
      stickToBottomRef.current = distanceToBottom <= 24;

      if (activeSectionRafRef.current) return;
      activeSectionRafRef.current = window.requestAnimationFrame(() => {
        activeSectionRafRef.current = null;
        updateActiveSectionFromScroll();
      });
    };

    onScroll();
    container.addEventListener("scroll", onScroll);
    return () => {
      container.removeEventListener("scroll", onScroll);
      if (activeSectionRafRef.current) {
        window.cancelAnimationFrame(activeSectionRafRef.current);
        activeSectionRafRef.current = null;
      }
    };
  }, [updateActiveSectionFromScroll]);

  // 新消息追加/清空时刷新一次 active section（不在流式内容每次变化时都跑）
  useEffect(() => {
    if (!messagesContainerRef.current) return;
    window.requestAnimationFrame(() => updateActiveSectionFromScroll());
  }, [messages.length, updateActiveSectionFromScroll]);

  // 流式阶段的轻量渲染：支持 <Analyze>/<Code> 等块，但避免高开销的 Markdown/高亮解析
  const renderMessageWithSectionsStreaming = useCallback(
    (content: string, messageIndex?: number) => {
      const sectionTypes = [
        "Analyze",
        "Understand",
        "Code",
        "Execute",
        "Answer",
        "File",
        "TaskTree",
        "DataDictionary",
      ] as const;
      const sectionConfigs: Record<
        (typeof sectionTypes)[number],
        { icon: string; color: string }
      > = {
        Analyze: {
          icon: "🔍",
          color:
            "bg-blue-50 border-blue-200 dark:bg-blue-950/30 dark:border-blue-800",
        },
        Understand: {
          icon: "🧠",
          color:
            "bg-cyan-50 border-cyan-200 dark:bg-cyan-950/30 dark:border-cyan-800",
        },
        Code: {
          icon: "💻",
          color:
            "bg-gray-50 border-gray-200 dark:bg-gray-950/30 dark:border-gray-700",
        },
        Execute: {
          icon: "⚡",
          color:
            "bg-orange-50 border-orange-200 dark:bg-orange-950/30 dark:border-orange-800",
        },
        Answer: {
          icon: "✅",
          color:
            "bg-blue-100 border-blue-300 dark:bg-blue-950/45 dark:border-blue-700",
        },
        File: {
          icon: "📎",
          color:
            "bg-purple-50 border-purple-200 dark:bg-purple-950/30 dark:border-purple-800",
        },
        TaskTree: {
          icon: "🌲",
          color:
            "bg-amber-50 border-amber-200 dark:bg-amber-950/30 dark:border-amber-800",
        },
        DataDictionary: {
          icon: "📚",
          color:
            "bg-amber-50 border-amber-200 dark:bg-amber-950/30 dark:border-amber-800",
        },
      };

      // 没有结构化标签时，保持最轻量文本渲染（避免每个 chunk 都触发 Markdown/高亮重解析）
      if (!content.includes("<")) {
        return (
          <div className="text-sm break-words whitespace-pre-wrap">
            {content}
          </div>
        );
      }

      const parts: React.ReactNode[] = [];
      const sectionTypeAliasMap: Record<string, StructuredSectionType> = {
        analyze: "Analyze",
        understand: "Understand",
        code: "Code",
        execute: "Execute",
        answer: "Answer",
        file: "File",
        tasktree: "TaskTree",
        datadictionary: "DataDictionary",
      };
      const openRe = /<(Analyze|Understand|Code|Execute|Answer|File|TaskTree|DataDictionary)>/gi;
      let cursor = 0;
      let sectionIndex = 0;
      let m: RegExpExecArray | null;

      while ((m = openRe.exec(content)) !== null) {
        const rawType = (m[1] || "").trim();
        const type = sectionTypeAliasMap[rawType.toLowerCase()];
        if (!type) {
          continue;
        }
        const start = m.index;

        if (start > cursor) {
          const before = content.slice(cursor, start);
          parts.push(
            <StreamingMarkdownBlock
              key={`stream-md-${cursor}`}
              className="markdown-content mb-2"
              content={before}
              renderMarkdownContent={renderMarkdownContent}
            />
          );
        }

        const openTag = m[0];
        const openEnd = start + openTag.length;
        const closeRe = new RegExp(`</${type}>`, "i");
        const closeMatch = closeRe.exec(content.slice(openEnd));
        const closeIdx = closeMatch ? openEnd + closeMatch.index : -1;
        const isComplete = closeIdx !== -1;
        const bodyEnd = isComplete ? closeIdx : content.length;
        const closeTagLength = closeMatch ? closeMatch[0].length : (`</${type}>`).length;
        const body = content.slice(openEnd, bodyEnd).trim();

        const baseKey = `${type}-${sectionIndex}`;
        const msgKey =
          messageIndex !== undefined ? `msg${messageIndex}-${type}-${sectionIndex}` : baseKey;
        const sectionKey = msgKey;
        const isCollapsed =
          (collapsedSections as any)[msgKey] ??
          (collapsedSections as any)[baseKey] ??
          false;
        const sectionConfig = sectionConfigs[type] || sectionConfigs.Analyze;

        const toggleSection = () => {
          setCollapsedSections((prev) => {
            const next = { ...prev } as Record<string, boolean>;
            const current = (prev as any)[msgKey] ?? (prev as any)[baseKey] ?? false;
            next[msgKey] = !current;
            next[baseKey] = !current;
            return next;
          });
        };

        parts.push(
          <div
            key={`stream-section-${sectionKey}`}
            className={`mb-4 border rounded-lg overflow-hidden ${sectionConfig.color}`}
            data-section={type}
            data-section-key={sectionKey}
          >
            <div className="flex items-center justify-between px-3 py-2 bg-white/60 dark:bg-black/30 border-b border-black/5 dark:border-white/10">
              <div className="flex items-center gap-2 min-w-0">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={toggleSection}
                  className="h-5 w-5 p-0 text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                >
                  {isCollapsed ? (
                    <ChevronRight className="h-3 w-3" />
                  ) : (
                    <ChevronDown className="h-3 w-3" />
                  )}
                </Button>
                <span className="text-sm">{sectionConfig.icon}</span>
                <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
                  {type}
                </span>
                {!isComplete && (
                  <span className="text-xs text-gray-500 dark:text-gray-400">
                    （生成中）
                  </span>
                )}
              </div>
            </div>
            {!isCollapsed && (
              <div className="p-3">
                <StreamingSectionBody
                  type={type}
                  content={body}
                  isComplete={isComplete}
                  renderSectionContent={renderSectionContent}
                  renderExecuteContent={renderExecuteSectionContent}
                />
              </div>
            )}
          </div>
        );

        sectionIndex += 1;
  cursor = isComplete ? closeIdx + closeTagLength : content.length;
        openRe.lastIndex = cursor;

        if (!isComplete) break;
      }

      if (cursor < content.length) {
        const after = content.slice(cursor);
        if (after.trim()) {
          parts.push(
            <div key="stream-text-end" className="text-sm break-words whitespace-pre-wrap">
              {after}
            </div>
          );
        }
      }

      if (parts.length === 0) {
        return (
          <div className="text-sm break-words whitespace-pre-wrap">
            {content}
          </div>
        );
      }

      return <>{parts}</>;
    },
    [collapsedSections, renderMarkdownContent, renderSectionContent]
  );

  const renderMessageWithSections = useCallback((
    content: string,
    messageIndex?: number
  ) => {
    const sectionConfigs = {
      Analyze: {
        icon: "🔍",
        color:
          "bg-blue-50 border-blue-200 dark:bg-blue-950/30 dark:border-blue-800",
      },
      Understand: {
        icon: "🧠",
        color:
          "bg-cyan-50 border-cyan-200 dark:bg-cyan-950/30 dark:border-cyan-800",
      },
      Code: {
        icon: "💻",
        color:
          "bg-gray-50 border-gray-200 dark:bg-gray-950/30 dark:border-gray-700",
      },
      Execute: {
        icon: "⚡",
        color:
          "bg-orange-50 border-orange-200 dark:bg-orange-950/30 dark:border-orange-800",
      },
      Answer: {
        icon: "✅",
        color:
          "bg-blue-100 border-blue-300 dark:bg-blue-950/45 dark:border-blue-700",
      },
      File: {
        icon: "📎",
        color:
          "bg-purple-50 border-purple-200 dark:bg-purple-950/30 dark:border-purple-800",
      },
      TaskTree: {
        icon: "🌲",
        color:
          "bg-amber-50 border-amber-200 dark:bg-amber-950/30 dark:border-amber-800",
      },
      DataDictionary: {
        icon: "📚",
        color:
          "bg-amber-50 border-amber-200 dark:bg-amber-950/30 dark:border-amber-800",
      },
    };

    // 首先分割内容，找出所有标签
    const allMatches: Array<{
      type: keyof typeof sectionConfigs;
      content: string;
      position: number;
      fullMatch: string;
    }> = [];

    Object.keys(sectionConfigs).forEach((type) => {
      // 使用 [\s\S]*? 以兼容不支持 s 标志的环境
      const regex = new RegExp(`<${type}>([\\s\\S]*?)</${type}>`, "gi");
      let match;

      while ((match = regex.exec(content)) !== null) {
        allMatches.push({
          type: type as keyof typeof sectionConfigs,
          content: match[1].trim(),
          position: match.index,
          fullMatch: match[0],
        });
      }
    });

    // 如果没有找到结构化标签，渲染为 Markdown
    if (allMatches.length === 0) {
      return (
        <div className="markdown-content">{renderMarkdownContent(content)}</div>
      );
    }

    // 按位置排序
    allMatches.sort((a, b) => a.position - b.position);

    const parts = [];
    let lastPosition = 0;

    allMatches.forEach((match, index) => {
      // 添加标签前的普通文本
      if (match.position > lastPosition) {
        const beforeText = content.slice(lastPosition, match.position);
        if (beforeText.trim()) {
          parts.push(
            <div key={`text-${index}`} className="markdown-content mb-2">
              {renderMarkdownContent(beforeText)}
            </div>
          );
        }
      }

      // 添加结构化标签
      const config = sectionConfigs[match.type];
      const baseKey = `${match.type}-${index}`;
      const msgKey =
        messageIndex !== undefined
          ? `msg${messageIndex}-${match.type}-${index}`
          : baseKey;
      const sectionKey = msgKey;
      const isCollapsed =
        (collapsedSections as any)[msgKey] ??
        (collapsedSections as any)[baseKey] ??
        false;

      const toggleSection = () => {
        setCollapsedSections((prev) => {
          const next = { ...prev } as Record<string, boolean>;
          const current =
            (prev as any)[msgKey] ?? (prev as any)[baseKey] ?? false;
          next[msgKey] = !current;
          next[baseKey] = !current;
          return next;
        });
        setManualLocks((prev) => ({
          ...prev,
          [msgKey]: true,
          [baseKey]: true,
        }));
      };

      // 如果是 File 标签，解析其中的链接为卡片
      let sectionBody = match.content;
      let fileGallery: JSX.Element | null = null;
      if (match.type === "File") {
        const files = parseGeneratedFiles(match.content);
        if (files.length) {
          fileGallery = (
            <div className="mt-3">
              <div className="text-xs text-gray-500 mb-2">相关文件</div>
              <div className="grid grid-cols-2 gap-2">
                {files.map((f, i) => {
                  const correctedUrl = normalizeWorkspaceFileUrl(f.url);
                  const proxiedUrl = `${API_CONFIG.BACKEND_BASE_URL
                    }/proxy?url=${encodeURIComponent(correctedUrl)}`;
                  return (
                    <div
                      key={i}
                      className="border border-gray-200 dark:border-gray-700 rounded overflow-hidden bg-white dark:bg-black"
                    >
                      {f.isImage ? (
                        <a href={proxiedUrl} target="_blank" rel="noreferrer">
                          <img
                            src={proxiedUrl}
                            alt={f.name}
                            className="w-full h-28 object-contain bg-white dark:bg-black"
                          />
                        </a>
                      ) : (
                        <a
                          href={proxiedUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="block p-2 text-xs truncate hover:bg-gray-50 dark:hover:bg-gray-900"
                        >
                          {f.name}
                        </a>
                      )}
                      <div className="flex items-center justify-between px-2 py-1 border-t border-gray-200 dark:border-gray-800">
                        <div className="text-[10px] truncate max-w-[70%] text-gray-500">
                          {f.name}
                        </div>
                        <a
                          href={proxiedUrl}
                          download
                          className="text-[10px] text-blue-600 hover:underline"
                        >
                          下载
                        </a>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        }
      }

      parts.push(
        <div
          key={`section-${index}`}
          className="mb-4 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden"
          data-section={match.type}
          data-section-key={sectionKey}
        >
          <div className="flex items-center justify-between px-3 py-2 bg-gray-50 dark:bg-gray-800 border-b border-gray-200 dark:border-gray-700">
            <div className="flex items-center gap-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={toggleSection}
                className="h-5 w-5 p-0 text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
              >
                {isCollapsed ? (
                  <ChevronRight className="h-3 w-3" />
                ) : (
                  <ChevronDown className="h-3 w-3" />
                )}
              </Button>
              <span className="text-sm">{config.icon}</span>
              <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
                {match.type}
              </span>
            </div>
            <div className="flex items-center gap-1">
              {match.type === "Answer" && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={async () => {
                    if (isTyping) {
                      toast({
                        description: "执行中，暂时无法导出",
                        variant: "destructive",
                      });
                      return;
                    }
                    await exportReportBackendRef.current();
                  }}
                  className="h-5 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                  title="后端导出 PDF/MD 到 workspace"
                >
                  <Download className="h-3 w-3" />
                </Button>
              )}
              {(match.type === "Code" ||
                match.type === "Analyze" ||
                match.type === "Understand") && (
                  <>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={async () => {
                        const text =
                          match.type === "Code"
                            ? extractCode(match.content)
                            : match.content;
                        const ok = await copyToClipboard(text.trim());
                        toast({
                          description: ok ? "已复制" : "复制失败",
                          variant: ok ? undefined : "destructive",
                        });
                      }}
                      className="h-5 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                    >
                      <Copy className="h-3 w-3" />
                    </Button>
                    {match.type === "Code" && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          const code = extractCode(match.content);
                          setCodeEditorContent(code);
                          setSelectedCodeSection(match.content);
                          setShowCodeEditor(true);
                        }}
                        className="h-5 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                      >
                        <Edit className="h-3 w-3" />
                      </Button>
                    )}
                  </>
                )}
              {match.type === "Execute" && (
                <>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={async () => {
                      const executionOutput = extractCode(
                        sectionBody || match.content || ""
                      );
                      const textToCopy = executionOutput || sectionBody || "";
                      if (textToCopy.trim()) {
                        const ok = await copyToClipboard(textToCopy.trim());
                        toast({
                          description: ok ? "已复制" : "复制失败",
                          variant: ok ? undefined : "destructive",
                        });
                      }
                    }}
                    className="h-5 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                    title="复制此 Execute 的输出"
                  >
                    <Copy className="h-3 w-3" />
                  </Button>
                </>
              )}
              {match.type === "TaskTree" && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    const parsed = parseTaskTreeContent(match.content);
                    if (parsed) {
                      setTaskTreeData(parsed.tasks);
                      setSelectedTasks(collectTaskIds(parsed.tasks));
                      setShowTaskTreeDialog(true);
                    } else {
                      toast({ description: "任务树数据解析失败", variant: "destructive" });
                    }
                  }}
                  className="h-5 px-2 text-xs text-amber-600 hover:text-amber-700 dark:text-amber-400 dark:hover:text-amber-300"
                  title="选择分析任务"
                >
                  <ListTree className="h-3 w-3 mr-1" />
                  选择任务
                </Button>
              )}
              {match.type === "DataDictionary" && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setSystemSettingsTab("dictionary");
                    setShowSystemSettings(true);
                    void loadDataDictionary({ silent: true });
                  }}
                  className="h-5 px-2 text-xs text-amber-600 hover:text-amber-700 dark:text-amber-400 dark:hover:text-amber-300"
                  title="查看 AI 数据字典理解"
                >
                  <BookOpen className="h-3 w-3 mr-1" />
                  查看语义
                </Button>
              )}
            </div>
          </div>
          {!isCollapsed && (
            <div
              className={`p-3 ${match.type === "Answer" ? "answer-body" : ""}`}
            >
              {match.type === "TaskTree" ? (() => {
                const parsed = parseTaskTreeContent(match.content);
                if (parsed) {
                  const tasks = parsed.tasks;
                  const countAll = (nodes: TaskTreeNode[]): number => nodes.reduce((s, n) => s + 1 + (n.children ? countAll(n.children) : 0), 0);
                  return (
                    <div className="text-sm text-amber-700 dark:text-amber-300">
                      <div className="mb-2 font-medium">已生成 {tasks.length} 个主任务，共 {countAll(tasks)} 个分析步骤</div>
                      <div className="space-y-1">
                        {tasks.map(t => (
                          <div key={t.id} className="flex items-start gap-2">
                            <span className="text-amber-500 font-mono shrink-0">[{t.id}]</span>
                            <span>{t.name}</span>
                            {t.description && <span className="text-gray-400 text-xs ml-1">— {t.description}</span>}
                            {t.children && <span className="text-xs text-gray-400">(+{t.children.length} 子任务)</span>}
                          </div>
                        ))}
                      </div>
                      <div className="mt-3 text-xs text-gray-500">点击上方「选择任务」按钮来选择要执行的分析步骤</div>
                    </div>
                  );
                } else {
                  return <div className="text-sm text-gray-500">任务树数据格式异常，请重新生成</div>;
                }
              })() : match.type === "DataDictionary" ? (() => {
                const parsed = parseDataDictionaryContent(match.content);
                const itemCount = parsed?.items.length || 0;
                return (
                  <div className="text-sm text-amber-700 dark:text-amber-300">
                    <div className="mb-2 font-medium">
                      {itemCount > 0 ? `AI 已生成并记录 ${itemCount} 条数据字典理解` : "AI 已生成并记录数据字典理解"}
                    </div>
                    <div className="text-xs text-gray-500">
                      已保存为历史辅助释义；已确认数据字典以当前物理结构与离线资料融合结果为准。
                    </div>
                  </div>
                );
              })() : match.type === "Execute" ? renderExecuteSectionContent(sectionBody, true) : renderSectionContent(sectionBody)}
              {fileGallery}
            </div>
          )}
        </div>
      );

      lastPosition = match.position + match.fullMatch.length;
    });

    // 添加最后剩余的文本
    if (lastPosition < content.length) {
      const afterText = content.slice(lastPosition);
      if (afterText.trim()) {
        parts.push(
          <div key="text-end" className="markdown-content mt-2">
            {renderMarkdownContent(afterText)}
          </div>
        );
      }
    }

    return <>{parts}</>;
  }, [collapsedSections, isTyping, renderMarkdownContent, renderSectionContent, renderExecuteSectionContent, toast]);

  // 根据完整内容自动折叠：除最后一个块外全部折叠
  const autoCollapseForContent = useCallback(
    (content: string, messageIndex?: number) => {
      if (!autoCollapseEnabled) return;
      const sectionTypes = [
        "Analyze",
        "Understand",
        "Code",
        "Execute",
        "File",
        "Answer",
        "TaskTree",
        "DataDictionary",
      ] as const;
      const matches: Array<{ type: string; index: number; pos: number }> = [];
      sectionTypes.forEach((t) => {
        const re = new RegExp(`<${t}>([\\s\\S]*?)</${t}>`, "g");
        let m: RegExpExecArray | null;
        let local = 0;
        while ((m = re.exec(content)) !== null) {
          matches.push({ type: t, index: local++, pos: m.index });
        }
      });
      if (matches.length === 0) return;
      matches.sort((a, b) => a.pos - b.pos);
      const next: Record<string, boolean> = {};
      matches.forEach((m, i) => {
        const baseKey = `${m.type}-${i}`;
        const msgKey =
          messageIndex !== undefined ? `msg${messageIndex}-${m.type}-${i}` : null;
        const key = msgKey || baseKey;
        next[key] = i !== matches.length - 1; // 最后一个不折叠
      });
      setCollapsedSections((prev) => {
        const merged: Record<string, boolean> = { ...prev };
        // 只在未手动锁定的 key 上更新，保留用户手动状态
        for (const key in next) {
          const baseKey = key.replace(/^msg\d+-/, "");
          if (!manualLocks[key] && !manualLocks[baseKey]) merged[key] = next[key];
        }
        return merged;
      });
    },
    [autoCollapseEnabled, manualLocks]
  );

  const openReportTypePicker = () => {
    setPendingReportTypes(reportTypes);
    setShowReportTypePicker(true);
  };

  const cancelReportTypePicker = () => {
    setPendingReportTypes(reportTypes);
    setShowReportTypePicker(false);
  };

  const confirmReportTypePicker = () => {
    if (pendingReportTypes.length === 0) {
      toast({ description: "请至少选择一种报告类型", variant: "destructive" });
      return;
    }
    setReportTypes(pendingReportTypes);
    setShowReportTypePicker(false);
    toast({ description: `报告类型已更新为 ${pendingReportTypes.map((item) => item.toUpperCase()).join(", ")}` });
  };

  const openLanguagePicker = () => {
    setPendingAnalysisLanguage(analysisLanguage);
    setShowLanguagePicker(true);
  };

  const cancelLanguagePicker = () => {
    setPendingAnalysisLanguage(analysisLanguage);
    setShowLanguagePicker(false);
  };

  const confirmLanguagePicker = () => {
    const nextLanguage = normalizeAnalysisLanguage(pendingAnalysisLanguage);
    setAnalysisLanguage(nextLanguage);
    setPendingAnalysisLanguage(nextLanguage);
    setShowLanguagePicker(false);
    if (nextLanguage === "en") {
      toast({ description: "Analysis language switched to English." });
      return;
    }
    toast({ description: "分析语言已切换为中文（简体）" });
  };

  const loadSelectedDatabaseContextsIntoSession = useCallback(async (
    sourceIds: string[],
    options?: { silent?: boolean },
  ) => {
    const normalizedIds = sourceIds.map((item) => String(item || "").trim()).filter(Boolean);
    if (!normalizedIds.length || !sessionId) {
      return { loaded: 0, reused: 0, errors: [] as string[] };
    }

    const idSet = new Set(normalizedIds);
    const selectedSources = savedDbConnections.filter((connection) => idSet.has(connection.id));
    if (!selectedSources.length) {
      return { loaded: 0, reused: 0, errors: [] as string[] };
    }

    const errors: string[] = [];
    let loaded = 0;
    let reused = 0;

    for (const source of selectedSources) {
      try {
        const response = await fetch(API_URLS.DB_CONTEXT_LOAD, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            db_type: source.dbType,
            config: source.config,
            session_id: sessionId,
            username: currentUser || "default",
          }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || payload?.success === false) {
          throw new Error(payload?.detail || payload?.message || "数据库上下文生成失败");
        }
        if (payload?.already_loaded) {
          reused += 1;
        } else {
          loaded += 1;
        }
      } catch (error) {
        const message = error instanceof Error ? error.message : "数据库上下文生成失败";
        errors.push(`${source.label}: ${message}`);
      }
    }

    if (loaded > 0 || reused > 0) {
      await Promise.all([loadWorkspaceTree(), loadWorkspaceFiles()]);
    }

    if ((loaded > 0 || reused > 0) && !options?.silent) {
      toast({
        description:
          loaded > 0
            ? `已为 ${loaded} 个数据源生成上下文${reused > 0 ? `，${reused} 个已复用现有上下文` : ""}`
            : "所选数据源上下文已就绪",
      });
    }

    if (errors.length && !options?.silent) {
      toast({
        description: `部分数据源上下文生成失败：${errors[0]}`,
        variant: "destructive",
      });
    }

    return { loaded, reused, errors };
  }, [currentUser, loadWorkspaceFiles, loadWorkspaceTree, savedDbConnections, sessionId, toast]);

  const openDataSourcePicker = (overrideMessage?: string | null) => {
    setPendingDataSourceSelection({
      selectedDbSourceIds: effectiveSelectedDbSourceIds,
      allowFilesOnly: dataSourceSelection.allowFilesOnly || hasWorkspaceDataSource,
      generateContext: false,
    });
    setPendingSendOverrideMessage(overrideMessage ?? null);
    setShowDataSourceDialog(true);
  };

  const cancelDataSourcePicker = () => {
    setShowDataSourceDialog(false);
    setPendingSendOverrideMessage(null);
    setPendingDataSourceSelection(dataSourceSelection);
  };

  const confirmDataSourcePicker = async () => {
    const validIds = new Set(savedDbConnections.map((item) => item.id));
    const nextIds = pendingDataSourceSelection.selectedDbSourceIds.filter((id) => validIds.has(id));
    const hasAtLeastOneSource = nextIds.length > 0 || hasWorkspaceDataSource;

    if (!hasAtLeastOneSource) {
      toast({
        description: "请至少选择一个数据库数据源，或先上传文件后再开始分析。",
        variant: "destructive",
      });
      return;
    }

    setSelectedDbSourceIds(nextIds);
    setDataSourceSelection({
      selectedDbSourceIds: nextIds,
      allowFilesOnly: pendingDataSourceSelection.allowFilesOnly,
      generateContext: false,
    });
    setSourceSelectionExplicit(true);
    setShowDataSourceDialog(false);

    const queuedOverride = pendingSendOverrideMessage ?? undefined;
    setPendingSendOverrideMessage(null);

    const shouldSendNow =
      typeof queuedOverride === "string"
        ? queuedOverride.trim().length > 0
        : inputValue.trim().length > 0 || attachments.length > 0;

    if (!shouldSendNow) {
      toast({ description: "数据源选择已生效" });
      return;
    }

    void handleSendMessage(queuedOverride, {
      bypassSourceSelectionDialog: true,
      sourceSelectionConfirmed: true,
      confirmedSelectedDbSourceIds: nextIds,
    });
  };

  const handleRequireCaseFindingDatabaseSourceSelection = (reasonMessage?: string) => {
    if (reasonMessage) {
      toast({ description: reasonMessage, placement: "system" });
    }
    openDataSourcePicker(null);
  };

  const applyCaseFindingActionDataSourceSelection = useCallback(async (selection: {
    selectedDbSourceIds: string[];
    allowFilesOnly: boolean;
    generateContext: boolean;
  }) => {
    const validIds = new Set(savedDbConnections.map((item) => item.id));
    const nextIds = selection.selectedDbSourceIds.filter((id) => validIds.has(id));

    setSelectedDbSourceIds(nextIds);
    setDataSourceSelection({
      selectedDbSourceIds: nextIds,
      allowFilesOnly: Boolean(selection.allowFilesOnly),
      generateContext: selection.generateContext !== false,
    });
    setSourceSelectionExplicit(nextIds.length > 0 || Boolean(selection.allowFilesOnly));

    if (selection.generateContext !== false && nextIds.length > 0) {
      const contextLoadResult = await loadSelectedDatabaseContextsIntoSession(nextIds, { silent: true });
      if (contextLoadResult.errors.length) {
        toast({
          description: `部分数据源上下文生成失败：${contextLoadResult.errors[0]}`,
          variant: "destructive",
        });
      }
    }
  }, [loadSelectedDatabaseContextsIntoSession, savedDbConnections, toast]);

  const handleSendGuidance = async () => {
    if (!sideGuidanceText.trim()) return;
    setIsSubmittingGuidance(true);
    try {
      const response = await fetch(
        `${API_URLS.CHAT_GUIDANCE}?session_id=${encodeURIComponent(sessionId)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ guidance: sideGuidanceText }),
        }
      );
      if (response.ok) {
        setSideGuidanceHistory(prev => [...prev, sideGuidanceText]);
        toast({ description: "过程指导已提交，将在下一步分析中生效" });
        setSideGuidanceOpen(false);
        setSideGuidanceText("");
      } else {
        toast({ description: "提交失败，请重试", variant: "destructive" });
      }
    } catch (error) {
      console.error("Error sending guidance:", error);
      toast({ description: "提交失败，请重试", variant: "destructive" });
    } finally {
      setIsSubmittingGuidance(false);
    }
  };

  // === TaskTree 交互式任务选择相关函数 ===
  const toggleTask = useCallback((id: string, node: TaskTreeNode) => {
    setSelectedTasks(prev => {
      const next = new Set(prev);
      if (prev.has(id)) {
        next.delete(id);
        const removeDescendants = (n: TaskTreeNode) => { next.delete(n.id); n.children?.forEach(removeDescendants); };
        node.children?.forEach(removeDescendants);
      } else {
        next.add(id);
        const addDescendants = (n: TaskTreeNode) => { next.add(n.id); n.children?.forEach(addDescendants); };
        node.children?.forEach(addDescendants);
      }
      return next;
    });
  }, []);

  const selectAllTasks = useCallback(() => {
    if (!taskTreeData) return;
    setSelectedTasks(collectTaskIds(taskTreeData));
  }, [taskTreeData]);

  const deselectAllTasks = useCallback(() => setSelectedTasks(new Set()), []);

  // 在指定父节点下（parentId 为 null 表示根级）插入多个自定义任务，并默认选中
  const addTasks = useCallback((parentId: string | null, names: string[]) => {
    if (!taskTreeData || names.length === 0) return;
    const existing = collectTaskIds(taskTreeData);
    let counter = 1;
    const genId = () => {
      let id = `custom-${counter}`;
      while (existing.has(id)) {
        counter++;
        id = `custom-${counter}`;
      }
      existing.add(id);
      return id;
    };
    const newNodes: TaskTreeNode[] = names.map((name) => ({
      id: genId(),
      name: name.trim(),
      description: "",
    }));
    const newIds = newNodes.map((n) => n.id);

    setTaskTreeData((prev) => {
      if (!prev) return prev;
      if (parentId === null) return [...prev, ...newNodes];
      const insert = (nodes: TaskTreeNode[]): TaskTreeNode[] =>
        nodes.map((n) => {
          if (n.id === parentId) {
            return { ...n, children: [...(n.children ?? []), ...newNodes] };
          }
          if (n.children) return { ...n, children: insert(n.children) };
          return n;
        });
      return insert(prev);
    });

    setSelectedTasks((prev) => {
      const next = new Set(prev);
      newIds.forEach((id) => next.add(id));
      return next;
    });
  }, [taskTreeData]);

  const handleSendMessage = async (
    overrideMessage?: string,
    options?: {
      bypassSourceSelectionDialog?: boolean;
      sourceSelectionConfirmed?: boolean;
      confirmedSelectedDbSourceIds?: string[];
      confirmedAnalysisMode?: string;
      confirmedConversationMode?: "analysis" | "chat";
      // 续传重试：把 messageText 作为「系统续传指令」发送，但不计入用户历史输入
      isRetry?: boolean;
    }
  ) => {
    const messageText = overrideMessage ?? inputValue;
    const outgoingAttachments = overrideMessage ? [] : attachments;
    const roleForRequest = options?.confirmedConversationMode ?? conversationMode;
    const isChatRequest = roleForRequest === "chat";
    if (isTyping) return;
    if (!messageText.trim() && outgoingAttachments.length === 0) return;

    if (!isModelProviderConfigured) {
      setShowModelConfigAlert(true);
      return;
    }

    const selectedSourceIdsForRequest = (() => {
      if (options?.confirmedSelectedDbSourceIds) {
        const availableIds = new Set(savedDbConnections.map((item) => item.id));
        return options.confirmedSelectedDbSourceIds.filter((id) => availableIds.has(id));
      }
      return effectiveSelectedDbSourceIds;
    })();

    const selectedIdSet = new Set(selectedSourceIdsForRequest);
    const selectedSourcesForRequest = savedDbConnections.filter((item) => selectedIdSet.has(item.id));
    const hasDataSource = selectedSourcesForRequest.length > 0 || hasWorkspaceDataSource;
    const shouldPromptSourceSelection =
      !options?.bypassSourceSelectionDialog &&
      savedDbConnections.length > 1 &&
      !sourceSelectionExplicit;

    const shouldPromptMissingSourceSelection =
      !options?.bypassSourceSelectionDialog &&
      savedDbConnections.length > 0 &&
      selectedSourcesForRequest.length === 0 &&
      !hasWorkspaceDataSource;

    if (!isChatRequest && (shouldPromptSourceSelection || shouldPromptMissingSourceSelection)) {
      openDataSourcePicker(overrideMessage ?? null);
      return;
    }

    if (!isChatRequest && !hasDataSource) {
      toast({
        description: "请至少选择一个数据库数据源，或先上传一个数据文件后再开始分析。",
        variant: "destructive",
      });
      setSystemSettingsTab("database");
      setShowSystemSettings(true);
      return;
    }

    if (options?.sourceSelectionConfirmed) {
      setSourceSelectionExplicit(true);
    }

    analysisEpochRef.current += 1;
    setShowStallDialog(false);
    setIsLoadingRuntimeAnalysisTrace(false);
    abortControllerRef.current?.abort();
    manualStepNavigationRef.current = false;
    stickToBottomRef.current = true;
    const databaseSourcesForRequest = selectedSourcesForRequest;
    const modeForRequest = options?.confirmedAnalysisMode ?? analysisMode;
    analysisRetryContextRef.current = createAnalysisRetryContext(
      `${currentUser}:${sessionId}`, modeForRequest, selectedSourceIdsForRequest, roleForRequest,
    );

    setIsAnalyzing(!isChatRequest);
    runtimeTraceExcludeRunIdRef.current = runtimeAnalysisRun?.run_id || runtimeTraceExcludeRunIdRef.current;
    setRuntimeAnalysisRun(null);
    setRuntimeAnalysisEvents([]);
    const baseMessageIndex = messages.length;
    const aiMessageIndex = baseMessageIndex + 1;

    // 检测用户消息中是否指定了报告类型
    const userInput = messageText.toLowerCase();
    const detectedTypes: string[] = [];
    if (userInput.includes("markdown") || /\bmd\b/.test(userInput)) detectedTypes.push("md");
    if (userInput.includes("pdf")) detectedTypes.push("pdf");
    if (userInput.includes("docx") || userInput.includes("word")) detectedTypes.push("docx");
    if (userInput.includes("pptx") || userInput.includes("ppt")) detectedTypes.push("pptx");
    const normalizedDetectedTypes = isChatRequest ? [] : Array.from(new Set(detectedTypes));
    const effectiveReportTypes = normalizedDetectedTypes.length > 0 ? normalizedDetectedTypes : reportTypes;
    if (normalizedDetectedTypes.length > 0) {
      setReportTypes(normalizedDetectedTypes);
      setPendingReportTypes(normalizedDetectedTypes);
    }

    const newMessage: Message = {
      conversationMode: roleForRequest,
      id: createClientId(),
      content: messageText,
      sender: "user",
      timestamp: new Date(),
      attachments: outgoingAttachments.length > 0 ? [...outgoingAttachments] : undefined,
    };

    if (messageText.trim() && !options?.isRetry) {
      setHistoryInputs((prev) => [...prev, messageText.trim()]);
    }

    setMessages((prev) => [...prev, newMessage]);
    if (!overrideMessage) setInputValue("");
    setAttachments([]);
    setIsTyping(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;
    let streamReader: ReadableStreamDefaultReader<Uint8Array> | undefined;
    let activeAiId: string | null = null;

    try {
      const response = await fetch(API_URLS.CHAT_COMPLETIONS, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...getAnalysisHistoryAuthHeaders(),
        },
        signal: controller.signal,
        body: JSON.stringify({
          model: "DeepAnalyze-8B", // 修正模型名
          username: currentUser || "default", // 添加 username
          messages: [
            ...messages
              .filter((m) => !m.localOnly && (m.conversationMode ?? "analysis") === roleForRequest)
              .map((msg) => ({
                role: msg.sender === "user" ? "user" : "assistant",
                content: msg.content,
              })),
            {
              role: "user",
              content: messageText,
            },
          ],
          stream: true, // [修改] 明确开启流式模式
          session_id: sessionId,
          strategy: analysisStrategy,
          analysis_mode: modeForRequest,
          conversation_mode: roleForRequest,
          analysis_language: analysisLanguage,
          report_types: effectiveReportTypes,
          selected_database_sources: databaseSourcesForRequest,
          source_selection_explicit:
            Boolean(options?.sourceSelectionConfirmed) ||
            sourceSelectionExplicit,
          model_provider: modelProviderConfig,
          ...(temperature !== null && { temperature }),
        }),
      });

      if (controller.signal.aborted || abortControllerRef.current !== controller) return;
      const contentType = response.headers.get("content-type") || "";

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      // 情况1: 非流式 JSON (兜底)
      if (contentType.includes("application/json")) {
        const data = await response.json();
        if (controller.signal.aborted || abortControllerRef.current !== controller) return;
        const content = data?.choices?.[0]?.message?.content || "";
        const fallbackAiId = createClientId();
        setMessages((prev) => [
          ...prev,
          {
            id: fallbackAiId,
            conversationMode: roleForRequest,
            sender: "ai",
            content,
            timestamp: new Date(),
          },
        ]);
        if (!isChatRequest) autoCollapseForContent(content, aiMessageIndex);
        if (!isChatRequest && /<file>/i.test(content)) {
          await loadWorkspaceTree();
          await loadWorkspaceFiles();
        }
        if (!isChatRequest) {
          void loadAnalysisHistory({ silent: true });
          void loadRuntimeAnalysisTrace({ silent: true });
        }
        setIsTyping(false);
        setIsAnalyzing(false);
        return;
      }

      // 情况2: 流式响应 (NDJSON / SSE)
      const reader = response.body?.getReader();
      streamReader = reader;
      activeStreamReaderRef.current = reader || null;
      const decoder = new TextDecoder();
      if (!reader) {
        setIsTyping(false);
        setStreamingMessageId(null);
        return;
      }

      // 预先插入 AI 消息占位
      const aiMsgId = createClientId();
      activeAiId = aiMsgId;
      setStreamingMessageId(aiMsgId);
      setMessages((prev) => [
        ...prev,
        {
          id: aiMsgId,
          conversationMode: roleForRequest,
          sender: "ai",
          content: "",
          timestamp: new Date(),
        },
      ]);

      aiPendingContentRef.current = "";
      aiDisplayedContentRef.current = "";

      if (streamRafRef.current) {
        cancelAnimationFrame(streamRafRef.current);
        streamRafRef.current = null;
      }

      // [修改] 用于在本地累积完整的消息内容
      let accumulatedMessage = "";

      // 更新 UI 的辅助函数
      const flushAiMessage = (visibleText: string) => {
        if (abortControllerRef.current !== controller) return;
        setMessages((prev) => {
          const next = [...prev];
          const idx = next.findIndex((m) => m.id === aiMsgId);
          if (idx >= 0) {
            next[idx] = { ...next[idx], content: visibleText };
          }
          return next;
        });

        if (!isChatRequest && /<file>/i.test(visibleText)) {
          if (fileRefreshTimerRef.current) {
            window.clearTimeout(fileRefreshTimerRef.current);
          }
          const fileEpoch = analysisEpochRef.current;
          fileRefreshTimerRef.current = window.setTimeout(async () => {
            if (fileEpoch !== analysisEpochRef.current) return;
            await loadWorkspaceTree();
            await loadWorkspaceFiles();
            fileRefreshTimerRef.current = null;
          }, 300);
        }
      };

      const scheduleFlushAiMessage = () => {
        if (streamRafRef.current !== null) {
          return;
        }
        streamRafRef.current = requestAnimationFrame(() => {
          streamRafRef.current = null;
          const pending = aiPendingContentRef.current;
          if (aiDisplayedContentRef.current === pending) {
            return;
          }
          aiDisplayedContentRef.current = pending;
          flushAiMessage(pending);
        });
      };

      flushAiMessage(isChatRequest ? "正在连接模型，准备回复…" : STREAM_STARTING_STATUS);

      let buffer = "";
      let stalled = false;

      while (true) {
        let chunk: ReadableStreamReadResult<Uint8Array>;
        try {
          chunk = await readStreamChunkWithTimeout(reader, LLM_STALL_TIMEOUT_MS);
        } catch (error) {
          if (error instanceof Error && error.message === LLM_STALL_MARKER) {
            stalled = true;
            break;
          }
          throw error;
        }

        if (controller.signal.aborted || abortControllerRef.current !== controller) return;
        const { done, value } = chunk;
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          const streamError = extractStreamingError(line);
          if (streamError) throw new Error(streamError);
          const deltaContent = extractStreamingDelta(line);
          if (deltaContent !== null) {
            if (!accumulatedMessage) {
              // 首个真实回传内容到达：当前分析模型确认可用（蓝 → 绿）
              markAnalysisModelConnected();
            }
            accumulatedMessage += deltaContent;
            aiPendingContentRef.current = accumulatedMessage;
            scheduleFlushAiMessage();
          }
        }
      }

      if (controller.signal.aborted || abortControllerRef.current !== controller) return;
      if (stalled) {
        // 远端模型 120 秒无反馈：中止当前请求，保留已产出内容，弹出「重试/取消」对话框
        controller.abort();
        if (streamRafRef.current) {
          cancelAnimationFrame(streamRafRef.current);
          streamRafRef.current = null;
        }
        const partial = accumulatedMessage.trim() ? accumulatedMessage : (isChatRequest ? "模型暂未返回回复，请重试。" : STREAM_STARTING_STATUS);
        aiDisplayedContentRef.current = partial;
        flushAiMessage(partial);
        setShowStallDialog(true);
        return;
      }

      if (controller.signal.aborted || abortControllerRef.current !== controller) return;
      const tail = `${buffer}${decoder.decode()}`;
      if (tail.trim()) {
        const streamError = extractStreamingError(tail);
        if (streamError) throw new Error(streamError);
        const deltaContent = extractStreamingDelta(tail);
        if (deltaContent !== null) {
          accumulatedMessage += deltaContent;
          aiPendingContentRef.current = accumulatedMessage;
          scheduleFlushAiMessage();
        }
      }

      // 流束后，确保最终内容完全显示
      // 停止动画循环
      if (streamRafRef.current) {
        cancelAnimationFrame(streamRafRef.current);
        streamRafRef.current = null;
      }
      // 强制同步最后状态
      const finalMessage = accumulatedMessage.trim() ? accumulatedMessage : (isChatRequest ? "模型未返回回复，请检查连接后重试。" : STREAM_EMPTY_FALLBACK);
      aiDisplayedContentRef.current = finalMessage;
      flushAiMessage(finalMessage);
      if (!isChatRequest) autoCollapseForContent(accumulatedMessage, aiMessageIndex);

      // 检测 <TaskTree> 并自动弹出交互式任务选择对话框
      if (!isChatRequest && /<tasktree>/i.test(accumulatedMessage)) {
        const taskTreeMatch = accumulatedMessage.match(/<tasktree>([\s\S]*?)<\/tasktree>/i);
        if (taskTreeMatch) {
          const parsed = parseTaskTreeContent(taskTreeMatch[1]);
          if (parsed) {
            setTaskTreeData(parsed.tasks);
            setSelectedTasks(collectTaskIds(parsed.tasks));
            const taskEpoch = analysisEpochRef.current;
            setTimeout(() => { if (analysisEpochRef.current === taskEpoch) setShowTaskTreeDialog(true); }, 300);
          } else {
            console.warn("[TaskTree] JSON 解析失败, 原始内容:", taskTreeMatch[1].slice(0, 200));
          }
        }
      }

      // 检测 <DataDictionary> 并自动写入知识库，不再弹出确认对话框
      if (!isChatRequest && /<datadictionary>/i.test(accumulatedMessage)) {
        const dictionaryMatch = accumulatedMessage.match(/<datadictionary>([\s\S]*?)<\/datadictionary>/i);
        if (dictionaryMatch) {
          const parsed = parseDataDictionaryContent(dictionaryMatch[1]);
          if (parsed) {
            try {
              await persistAiDataDictionaryEntries(parsed.items, { silent: true });
            } catch (error) {
              console.warn("[DataDictionary] 自动写入知识库失败:", error);
            }
          } else {
            console.warn("[DataDictionary] JSON 解析失败, 原始内容:", dictionaryMatch[1].slice(0, 200));
          }
        }
      }

      // 结束后刷新一次文件列表确保无遗漏
      await loadWorkspaceFiles();
      await loadWorkspaceTree();
      if (!isChatRequest) {
        void loadAnalysisHistory({ silent: true });
        void loadRuntimeAnalysisTrace({ silent: true });
      }
      if (controller.signal.aborted || abortControllerRef.current !== controller) return;
      setIsTyping(false); // 结束加载状态
      setIsAnalyzing(false);
      setStreamingMessageId(null);

    } catch (error) {
      if (isAnalysisCancelled(controller.signal)) return;
      if (abortControllerRef.current !== controller) return;
      console.error("Error sending message:", error);
      if (isChatRequest && activeAiId) {
        const reason = error instanceof Error ? error.message : "聊天回复失败，请检查模型连接后重试。";
        setMessages(previous => previous.map(message => message.id === activeAiId ? { ...message, content: `${message.content.startsWith("正在连接模型") ? "" : message.content}\n\n${reason}`.trim() } : message));
      }
      toast({ description: isChatRequest ? "聊天连接中断，请检查模型连接后重试。" : "分析连接中断，请查看分析历史中的最后执行步骤后重试。", variant: "destructive" });
      if (!isChatRequest) {
        void loadAnalysisHistory({ silent: true });
        void loadRuntimeAnalysisTrace({ silent: true });
      }
    } finally {
      try {
        streamReader?.releaseLock();
      } catch {
        // 卡住中止时可能仍有 pending read，releaseLock 会抛错，忽略即可
      }
      // A cancelled older request must never clear a newer request's state.
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        activeStreamReaderRef.current = null;
        if (streamRafRef.current) {
          cancelAnimationFrame(streamRafRef.current);
          streamRafRef.current = null;
        }
        setIsTyping(false);
        setIsAnalyzing(false);
        setStreamingMessageId(null);
      }
    }
  };

  useEffect(() => {
    const pendingAutoSend = pendingCaseFindingAutoSendRef.current;
    if (!pendingAutoSend || pendingAutoSend.sessionId !== sessionId) {
      return;
    }
    pendingCaseFindingAutoSendRef.current = null;
    setInputValue("");
    void handleSendMessage(pendingAutoSend.prompt, {
      bypassSourceSelectionDialog: true,
      sourceSelectionConfirmed: true,
      confirmedSelectedDbSourceIds: pendingAutoSend.confirmedSelectedDbSourceIds,
    });
  }, [handleSendMessage, sessionId]);

  // 调整任务树：同级上移/下移、升级一层、降级并入上一任务（均在前端树结构上完成）
  const moveTaskInTreeData = useCallback((taskId: string, direction: "up" | "down") => {
    setTaskTreeData((prev) => (prev ? moveTaskInTree(prev, taskId, direction) : prev));
  }, []);

  const promoteTaskInTreeData = useCallback((taskId: string) => {
    setTaskTreeData((prev) => (prev ? promoteTaskInTree(prev, taskId) : prev));
  }, []);

  const demoteTaskInTreeData = useCallback((taskId: string) => {
    setTaskTreeData((prev) => (prev ? demoteTaskInTree(prev, taskId) : prev));
  }, []);

  // Use the current render's handler so confirmation retains the latest conversation and source state.
  const handleConfirmTaskSelection = () => {
    if (!taskTreeData || selectedTasks.size === 0) return;
    const submission = buildTaskSelectionSubmission(taskTreeData, selectedTasks, analysisLanguage);
    setShowTaskTreeDialog(false);
    setSelectedTasks(new Set());
    setTaskTreeData(null);
    void handleSendMessage(submission.message, submission.options);
  };

  const handleFileUpload = async (
    event: React.ChangeEvent<HTMLInputElement>
  ) => {
    const files = event.target.files;
    if (!files) return;
    await uploadToDir("", files);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const removeAttachment = (id: string) => {
    setAttachments((prev) => prev.filter((att) => att.id !== id));
  };

  const formatFileSize = (bytes: number) => {
    if (bytes === 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
  };

  if (!isLoggedIn) {
    return (
      <>
        {/* 认证弹窗 */}
        <AuthDialog
          open={showAuthModal}
          onOpenChange={setShowAuthModal}
          isLoggedIn={isLoggedIn}
          isLoginMode={isLoginMode}
          authUsername={authUsername}
          setAuthUsername={setAuthUsername}
          authPassword={authPassword}
          setAuthPassword={setAuthPassword}
          registeredUsers={registeredUsers}
          onAuth={handleAuth}
          onToggleMode={() => setIsLoginMode(!isLoginMode)}
        />
      </>
    );
  }

  const layoutKey = `layout-${isLeftPanelDocked ? "left-docked" : "left-open"}-${isRightPanelDocked ? "right-docked" : "right-open"}`;
  const middlePanelDefaultSize =
    isLeftPanelDocked && isRightPanelDocked
      ? 88
      : isLeftPanelDocked || isRightPanelDocked
        ? 69
        : 50;
  const panelToggleButtonClass =
    "h-9 w-9 rounded-full border border-sky-200 bg-sky-50 p-0 text-sky-700 shadow-sm shadow-sky-900/5 hover:border-sky-300 hover:bg-sky-100 hover:text-sky-800 dark:border-sky-800/70 dark:bg-sky-950/50 dark:text-sky-300 dark:hover:border-sky-700 dark:hover:bg-sky-900/60";
  const dockedRailButtonClass =
    "h-11 w-11 rounded-2xl border border-slate-200/80 bg-white/90 p-0 text-slate-600 shadow-[0_10px_22px_rgba(15,23,42,0.08)] transition-all duration-200 hover:-translate-y-0.5 hover:border-sky-300 hover:bg-sky-50 hover:text-sky-700 dark:border-slate-700 dark:bg-slate-950/75 dark:text-slate-300 dark:hover:border-sky-700 dark:hover:bg-sky-950/40 dark:hover:text-sky-200";
  const dockedRailToggleButtonClass =
    "h-12 w-12 rounded-[20px] border border-sky-200 bg-[linear-gradient(180deg,rgba(240,249,255,0.98),rgba(224,242,254,0.94))] p-0 text-sky-700 shadow-[0_14px_30px_rgba(14,165,233,0.16)] transition-all duration-200 hover:-translate-y-0.5 hover:border-sky-300 hover:bg-sky-100 hover:text-sky-800 dark:border-sky-700/80 dark:bg-[linear-gradient(180deg,rgba(8,47,73,0.92),rgba(12,74,110,0.82))] dark:text-sky-200 dark:hover:border-sky-500 dark:hover:bg-sky-900/80";
  const composerToggleButtonClass =
    "h-9 w-9 rounded-md border border-emerald-200 bg-emerald-50 p-0 text-emerald-700 shadow-sm shadow-emerald-900/5 hover:border-emerald-300 hover:bg-emerald-100 hover:text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/50 dark:text-emerald-300 dark:hover:bg-emerald-900/60";

  return (
    <>
      <div
        className="h-screen bg-white dark:bg-black text-black dark:text-white"
        suppressHydrationWarning
      >
        <ResizablePanelGroup
          key={layoutKey}
          direction="horizontal"
          className="h-full min-h-0"
        >
          {/* Left Panel - Workspace Tree */}
          <ResizablePanel
            defaultSize={isLeftPanelDocked ? LEFT_PANEL_DOCKED_DEFAULT_SIZE : 25}
            minSize={isLeftPanelDocked ? LEFT_PANEL_DOCKED_MIN_SIZE : 10}
            className="min-h-0 min-w-0"
          >
            {isLeftPanelDocked ? (
              <div className="flex h-full flex-col items-center justify-between border-r border-gray-200 bg-white px-2.5 py-3 dark:border-gray-800 dark:bg-black">
                <div className="flex flex-col items-center gap-3">
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailToggleButtonClass}
                    title="展开左侧面板"
                    onClick={() => setIsLeftPanelDocked(false)}
                  >
                    <PanelLeftOpen className="h-5 w-5" />
                  </Button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    onChange={handleFileUpload}
                    className="hidden"
                    accept="*"
                    aria-label="上传文件"
                    title="上传文件"
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    title="上传文件"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload className="h-5 w-5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    title="风调雨顺"
                    onClick={() => setSideGuidanceOpen(true)}
                    disabled={messages.length <= 1}
                  >
                    <BookOpen className="h-5 w-5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    title="系统设置"
                    onClick={() => {
                      setSystemSettingsTab("model");
                      setShowSystemSettings(true);
                    }}
                  >
                    <Database className="h-5 w-5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    title="了解观雨"
                    onClick={() => setShowAgentIntro(true)}
                  >
                    <Sparkles className="h-5 w-5 text-blue-500" />
                  </Button>
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button
                        variant="ghost"
                        size="sm"
                        className={`${dockedRailButtonClass} text-gray-500 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 dark:hover:border-rose-800 dark:hover:bg-rose-950/40 dark:hover:text-rose-300`}
                        title="清空 workspace"
                      >
                        <Trash2 className="h-5 w-5" />
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>清空 workspace？</AlertDialogTitle>
                        <AlertDialogDescription>
                          将删除 workspace 根目录下的所有文件与文件夹，此操作不可撤销。
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>取消</AlertDialogCancel>
                        <AlertDialogAction
                          className="bg-red-600 hover:bg-red-700"
                          onClick={clearWorkspace}
                        >
                          确认清空
                        </AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                </div>

                <div className="flex flex-col items-center gap-2 rounded-[20px] border border-gray-200 bg-gray-50 px-2.5 py-3 shadow-[0_10px_24px_rgba(15,23,42,0.06)] dark:border-gray-700 dark:bg-gray-900/60">
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    title={hasSelectedDataSource ? "已选择数据源，点击调整" : "数据源未选择，点击配置"}
                    onClick={() => openDataSourcePicker(null)}
                  >
                    <Database className="h-5 w-5" />
                  </Button>
                  <span
                    className={`h-2.5 w-2.5 rounded-full ${hasSelectedDataSource ? "bg-emerald-500" : "bg-amber-500"}`}
                    title={hasSelectedDataSource ? "数据源已就绪" : "请先选择数据源"}
                  />
                </div>
              </div>
            ) : (
            <div className="flex flex-col min-h-0 min-w-0 h-full">
              <div className="flex items-center justify-between px-4 py-3 border-b border-gray-200 dark:border-gray-800 h-12">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-medium text-gray-600 dark:text-gray-400">
                    Files
                  </h2>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-5 w-5 p-0 text-gray-400 hover:text-blue-600 dark:text-gray-500 dark:hover:text-blue-400"
                    title="了解观雨"
                    onClick={() => setShowAgentIntro(true)}
                  >
                    <Sparkles className="h-3.5 w-3.5 text-blue-500" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                    title="风调雨顺 - 过程指导"
                    onClick={() => setSideGuidanceOpen(true)}
                    disabled={messages.length <= 1}
                  >
                    <BookOpen className="h-3 w-3 mr-1" />
                    风调雨顺
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                    title="系统设置"
                    onClick={() => {
                      setSystemSettingsTab("model");
                      setShowSystemSettings(true);
                    }}
                  >
                    <Database className="h-3 w-3 mr-1" />
                    系统设置
                  </Button>
                </div>
                <div
                  className="flex items-center gap-1"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={async (e) => {
                    e.preventDefault();
                    const items = Array.from(e.dataTransfer.files || []);
                    if (!items.length) return;
                    const form = new FormData();
                    items.forEach((f) => form.append("files", f));
                    const dir = contextTarget?.is_dir ? contextTarget.path : "";
                    try {
                      const url = `${API_URLS.WORKSPACE_UPLOAD_TO
                        }?dir=${encodeURIComponent(
                          dir
                        )}&session_id=${encodeURIComponent(sessionId)}&username=${currentUser || "default"}`;
                      await fetch(url, { method: "POST", body: form });
                      await loadWorkspaceTree();
                      await loadWorkspaceFiles();
                    } catch (err) {
                      console.error(err);
                    }
                  }}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    onChange={handleFileUpload}
                    className="hidden"
                    accept="*"
                    aria-label="上传文件"
                    title="上传文件"
                  />
                  {/* <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => fileInputRef.current?.click()}
                    className="h-6 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-500 dark:hover:text-gray-300"
                  >
                    <Paperclip className="h-3 w-3" />
                  </Button> */}
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-6 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-500 dark:hover:text-gray-300"
                        title="清空 workspace"
                      >
                        <Trash2 className="h-3 w-3" />
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>清空 workspace？</AlertDialogTitle>
                        <AlertDialogDescription>
                          将删除 workspace
                          根目录下的所有文件与文件夹，此操作不可撤销。
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>取消</AlertDialogCancel>
                        <AlertDialogAction
                          className="bg-red-600 hover:bg-red-700"
                          onClick={clearWorkspace}
                        >
                          确认清空
                        </AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={panelToggleButtonClass}
                    title="收起为工具栏"
                    onClick={() => setIsLeftPanelDocked(true)}
                  >
                    <PanelLeftClose className="h-[18px] w-[18px]" />
                  </Button>
                </div>
              </div>

              <div
                ref={treeContainerRef}
                className="flex-1 w-full min-h-0 overflow-y-auto overflow-x-hidden scrollbar-auto pl-3 pr-2 py-2"
              >
                <div className="mb-5 rounded-xl border border-slate-200/80 bg-[linear-gradient(180deg,rgba(255,255,255,0.96),rgba(248,250,252,0.96))] p-2.5 shadow-[0_12px_32px_rgba(15,23,42,0.08)] dark:border-slate-800 dark:bg-[linear-gradient(180deg,rgba(2,6,23,0.96),rgba(15,23,42,0.92))]">
                  <div className="grid grid-cols-2 gap-2.5">
                    <button
                      type="button"
                      onClick={handleGenerateDataProfileReport}
                      disabled={isGeneratingDataProfileReport || !canUseKnowledgeCard}
                      className="group relative h-20 w-full overflow-hidden rounded-lg border border-amber-300/60 bg-[linear-gradient(135deg,rgba(41,28,16,1),rgba(88,52,19,0.94)_52%,rgba(17,24,39,1))] text-left text-amber-50 shadow-[0_10px_26px_rgba(120,53,15,0.18)] transition-all duration-200 hover:-translate-y-0.5 hover:border-amber-200 hover:shadow-[0_18px_34px_rgba(245,158,11,0.18)] active:translate-y-[1px] active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-200/70 disabled:cursor-not-allowed disabled:opacity-70"
                      title={knowledgeCardTitle}
                    >
                      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_left,rgba(251,191,36,0.18),transparent_40%),linear-gradient(90deg,rgba(245,158,11,0.14)_1px,transparent_1px),linear-gradient(0deg,rgba(245,158,11,0.08)_1px,transparent_1px)] bg-[size:auto,18px_18px,18px_18px]" />
                      <div className="absolute inset-0 opacity-0 transition-opacity duration-200 group-hover:opacity-100 bg-[radial-gradient(circle_at_center,rgba(251,191,36,0.12),transparent_52%)]" />
                      <div className="absolute left-0 top-0 h-full w-24 bg-[linear-gradient(90deg,rgba(251,191,36,0.18),transparent)] opacity-90" />
                      <div className="absolute right-4 top-3 hidden gap-1.5 sm:flex transition-transform duration-200 group-hover:translate-x-0.5">
                        <span className="h-1.5 w-10 rounded-full bg-amber-100/60" />
                        <span className="h-1.5 w-4 rounded-full bg-amber-200/40" />
                      </div>
                      <div className="absolute right-4 bottom-3 hidden gap-1 sm:flex">
                        <span className="h-6 w-1 rounded-full bg-amber-100/30" />
                        <span className="h-6 w-1 rounded-full bg-amber-200/20" />
                        <span className="h-6 w-1 rounded-full bg-amber-100/30" />
                      </div>
                      <div className="absolute inset-x-3 bottom-2 h-px bg-gradient-to-r from-transparent via-amber-100/60 to-transparent opacity-0 transition-opacity duration-200 group-hover:opacity-100" />
                      <div className="relative z-10 flex h-full items-center gap-3 px-4">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-amber-200/50 bg-amber-100/10 shadow-inner shadow-amber-50/10 transition-transform duration-200 group-hover:scale-105">
                          {isGeneratingDataProfileReport ? (
                            <RefreshCw className="h-5 w-5 animate-spin text-amber-100" />
                          ) : (
                            <FileText className="h-5 w-5 text-amber-100" />
                          )}
                        </div>
                        <div className="min-w-0 transition-transform duration-200 group-hover:translate-x-0.5">
                          <div className="text-[10px] font-medium uppercase tracking-[0.24em] text-amber-200/70">Context</div>
                          <div className="mt-1 text-sm font-semibold tracking-[0.02em] text-amber-50">文件语义</div>
                          <div className="mt-1 text-[10px] text-amber-100/70">{canUseKnowledgeCard ? (isDbReady ? "文件与库关联已就绪" : "可生成文件语义") : "待上传数据文件"}</div>
                        </div>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setShowDatabaseRelationshipDialog(true);
                        void handleLoadSchemaGraph();
                      }}
                      disabled={isLoadingSchemaGraph || !isDbReady}
                      className="group relative h-20 w-full overflow-hidden rounded-lg border border-emerald-300/60 bg-[linear-gradient(135deg,rgba(8,27,30,1),rgba(5,88,91,0.92)_52%,rgba(15,23,42,1))] text-left text-emerald-50 shadow-[0_10px_26px_rgba(5,150,105,0.16)] transition-all duration-200 hover:-translate-y-0.5 hover:border-emerald-200 hover:shadow-[0_18px_34px_rgba(16,185,129,0.18)] active:translate-y-[1px] active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-200/70 disabled:cursor-not-allowed disabled:opacity-70"
                      title={isDbReady ? "展示数据库表关系与数据脉络" : "请先在系统设置中配置数据库连接"}
                    >
                      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(52,211,153,0.18),transparent_38%),linear-gradient(90deg,rgba(16,185,129,0.14)_1px,transparent_1px),linear-gradient(0deg,rgba(52,211,153,0.08)_1px,transparent_1px)] bg-[size:auto,18px_18px,18px_18px]" />
                      <div className="absolute inset-0 opacity-0 transition-opacity duration-200 group-hover:opacity-100 bg-[radial-gradient(circle_at_center,rgba(52,211,153,0.12),transparent_52%)]" />
                      <div className="absolute inset-y-0 right-0 w-28 bg-[linear-gradient(270deg,rgba(34,197,94,0.14),transparent)]" />
                      <div className="absolute right-6 top-4 hidden h-12 w-16 sm:block transition-transform duration-200 group-hover:translate-x-0.5">
                        <span className="absolute left-1 top-1 h-2.5 w-2.5 rounded-full border border-emerald-100/60 bg-emerald-200/20" />
                        <span className="absolute right-1 top-5 h-2.5 w-2.5 rounded-full border border-emerald-100/60 bg-emerald-200/20" />
                        <span className="absolute left-5 bottom-1 h-2.5 w-2.5 rounded-full border border-emerald-100/60 bg-emerald-200/20" />
                        <span className="absolute left-3 top-3 h-px w-8 rotate-[18deg] bg-emerald-100/50" />
                        <span className="absolute left-4 top-5 h-px w-7 -rotate-[24deg] bg-emerald-100/50" />
                      </div>
                      <div className="absolute inset-x-3 bottom-2 h-px bg-gradient-to-r from-transparent via-emerald-100/60 to-transparent opacity-0 transition-opacity duration-200 group-hover:opacity-100" />
                      <div className="relative z-10 flex h-full items-center gap-3 px-4">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-emerald-200/50 bg-emerald-100/10 shadow-inner shadow-emerald-50/10 transition-transform duration-200 group-hover:scale-105">
                          {isLoadingSchemaGraph ? (
                            <RefreshCw className="h-5 w-5 animate-spin text-emerald-100" />
                          ) : (
                            <GitBranch className="h-5 w-5 text-emerald-100" />
                          )}
                        </div>
                        <div className="min-w-0 transition-transform duration-200 group-hover:translate-x-0.5">
                          <div className="text-[10px] font-medium uppercase tracking-[0.24em] text-emerald-200/70">Lineage</div>
                          <div className="mt-1 text-sm font-semibold tracking-[0.02em] text-emerald-50">数据脉络</div>
                        </div>
                      </div>
                    </button>
                  </div>

                  <div
                    className={cn(
                      "group relative mt-2.5 flex h-20 cursor-pointer items-center overflow-hidden rounded-lg border text-xs select-none transition-all duration-200",
                      dropActive
                        ? "border-sky-300 bg-[linear-gradient(135deg,rgba(224,242,254,0.98),rgba(240,249,255,0.95))] text-sky-700 shadow-[0_16px_34px_rgba(14,165,233,0.16)] dark:border-sky-500/70 dark:bg-[linear-gradient(135deg,rgba(8,47,73,0.9),rgba(12,74,110,0.84))] dark:text-sky-100"
                        : "border-slate-300/80 bg-[linear-gradient(135deg,rgba(248,250,252,0.98),rgba(241,245,249,0.95))] text-slate-600 shadow-[inset_0_1px_0_rgba(255,255,255,0.6)] hover:border-slate-400 hover:shadow-[0_14px_30px_rgba(15,23,42,0.08)] dark:border-slate-700 dark:bg-[linear-gradient(135deg,rgba(15,23,42,0.92),rgba(30,41,59,0.88))] dark:text-slate-300",
                      isUploading ? "border-violet-300/70 text-violet-700 dark:border-violet-500/60 dark:text-violet-100" : "",
                    )}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDropActive(true);
                    }}
                    onDragLeave={() => setDropActive(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDropActive(false);
                      const files = e.dataTransfer.files;
                      if (files && files.length) uploadToDir("", files);
                    }}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <div className="absolute inset-0 bg-[linear-gradient(90deg,rgba(148,163,184,0.12)_1px,transparent_1px),linear-gradient(0deg,rgba(148,163,184,0.08)_1px,transparent_1px)] bg-[size:18px_18px] opacity-70" />
                    <div className="absolute inset-y-0 left-0 w-28 bg-[linear-gradient(90deg,rgba(255,255,255,0.35),transparent)] dark:bg-[linear-gradient(90deg,rgba(255,255,255,0.06),transparent)]" />
                    <div className="absolute right-4 top-3 hidden sm:flex items-center gap-1.5 text-[10px] uppercase tracking-[0.2em] opacity-60">
                      <span className="h-1.5 w-1.5 rounded-full bg-current" />
                      <span>{isUploading ? "Transfer" : dropActive ? "Drop" : "Ingress"}</span>
                    </div>
                    {/* 独立隐藏 input 兼容点击上传 */}
                    <input
                      ref={fileInputRef}
                      type="file"
                      multiple
                      onChange={handleFileUpload}
                      className="hidden"
                      accept="*"
                      aria-label="上传文件"
                      title="上传文件"
                    />
                    <div className="relative z-10 flex w-full items-center justify-between gap-3 px-4">
                      <div className="flex min-w-0 items-center gap-3">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-current/20 bg-white/35 dark:bg-white/6 transition-transform duration-200 group-hover:scale-105">
                          {isUploading ? (
                            <RefreshCw className="h-5 w-5 animate-spin" />
                          ) : (
                            <Upload className="h-5 w-5" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <div className="text-[10px] font-medium uppercase tracking-[0.24em] opacity-70">Ingress Bay</div>
                          <div className="mt-1 truncate text-sm font-semibold">拖拽或点击上传数据文件</div>
                        </div>
                      </div>
                      <div className="hidden shrink-0 sm:flex flex-col items-end gap-1">
                        <span className="rounded-full border border-current/20 px-2 py-0.5 text-[10px] uppercase tracking-[0.18em] opacity-80">
                          {isUploading ? "上传中" : "Workspace Root"}
                        </span>
                        <span className="text-[10px] opacity-65">支持拖拽批量投递</span>
                      </div>
                    </div>
                  </div>

                  {uploadMsg && (
                    <div className="px-1 pt-2 text-[11px] text-slate-500 dark:text-slate-400">
                      {uploadMsg}
                    </div>
                  )}
                </div>

                <div className="space-y-2.5">
                  <div className="grid grid-cols-5 gap-1.5">
                    {OUTPUT_CATEGORY_ORDER.map((category) => {
                      const meta = OUTPUT_CATEGORY_META[category];
                      const count = workspaceOutputFilesByCategory[category].length;
                      const isActive = activeWorkspaceOutputCategory === category;

                      return (
                        <button
                          key={category}
                          type="button"
                          onClick={() => setActiveWorkspaceOutputCategory(category)}
                          className={cn(
                            "min-w-0 rounded-xl border px-2 py-2 text-center transition-all duration-200",
                            isActive
                              ? meta.tone
                              : "border-slate-200/80 bg-white/90 text-slate-600 hover:border-slate-300 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-950/70 dark:text-slate-200 dark:hover:border-slate-700"
                          )}
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12px] font-semibold tracking-[0.01em]">
                              {meta.label}
                            </div>
                            <div className="mt-0.5 text-[10px] opacity-70">{count} 个</div>
                          </div>
                        </button>
                      );
                    })}
                  </div>

                  <div className="rounded-xl border border-slate-200/80 bg-white/90 p-2.5 shadow-[0_12px_28px_rgba(15,23,42,0.06)] dark:border-slate-800 dark:bg-slate-950/70">
                    <div className="mb-2.5 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                          {OUTPUT_CATEGORY_META[activeWorkspaceOutputCategory].label}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                          当前 {activeWorkspaceOutputFiles.length} 个文件
                          {workspaceOutputFiles.length > activeWorkspaceOutputFiles.length
                            ? ` · 全部 ${workspaceOutputFiles.length} 个`
                            : ""}
                        </div>
                      </div>
                      {workspaceOutputFiles.length > 1 ? (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-8 shrink-0 gap-1.5 px-2.5 text-[11px]"
                          onClick={downloadWorkspaceOutputsZip}
                          disabled={isDownloadingOutputsZip}
                        >
                          {isDownloadingOutputsZip ? (
                            <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Download className="h-3.5 w-3.5" />
                          )}
                          全部 ZIP
                        </Button>
                      ) : null}
                    </div>

                    {activeWorkspaceOutputFiles.length ? (
                      <div className="space-y-1.5">
                        {activeWorkspaceOutputFiles.map((file) => {
                          const ext = normalizeWorkspaceExtension(
                            file.name,
                            file.extension
                          );

                          return (
                            <div
                              key={file.path}
                              className="flex items-center gap-2 rounded-xl border border-slate-200/80 bg-slate-50/80 p-2 transition-colors hover:border-slate-300 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900/70 dark:hover:border-slate-700"
                            >
                              <button
                                type="button"
                                className="flex min-w-0 flex-1 items-center gap-3 text-left"
                                onClick={() => openPreview(file)}
                                onContextMenu={(event) =>
                                  onContextMenu(
                                    event,
                                    toWorkspaceNodeFromOutput(file)
                                  )
                                }
                              >
                                <div className="h-8 w-8 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-white p-1.5 dark:border-slate-700 dark:bg-slate-950">
                                  <FileIcon
                                    extension={ext}
                                    {...((defaultStyles as any)[ext] ||
                                      (defaultStyles as any).txt)}
                                  />
                                </div>
                                <div className="min-w-0 flex-1">
                                  <div className="flex items-center gap-2">
                                    <span className="truncate text-[13px] font-medium text-slate-900 dark:text-slate-100">
                                      {file.name}
                                    </span>
                                    {file.isGenerated && (
                                      <span className="inline-flex items-center gap-1 rounded-full border border-violet-200 bg-violet-50 px-2 py-0.5 text-[10px] font-medium text-violet-700 dark:border-violet-500/30 dark:bg-violet-500/10 dark:text-violet-200">
                                        <Sparkles className="h-3 w-3" />
                                        生成
                                      </span>
                                    )}
                                  </div>
                                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500 dark:text-slate-400">
                                    <span>{formatFileSize(file.size || 0)}</span>
                                    <span className="truncate">{file.path}</span>
                                  </div>
                                </div>
                              </button>

                              <div className="flex shrink-0 items-center gap-1">
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  className="h-7 px-2 text-[11px] text-slate-600 hover:bg-slate-200/70 dark:text-slate-200 dark:hover:bg-slate-800"
                                  onClick={() => openPreview(file)}
                                >
                                  预览
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  className="h-7 px-2 text-[11px] text-slate-600 hover:bg-slate-200/70 dark:text-slate-200 dark:hover:bg-slate-800"
                                  onClick={() =>
                                    downloadFileByUrl(file.name, file.download_url)
                                  }
                                >
                                  <Download className="mr-1 h-3.5 w-3.5" />
                                  下载
                                </Button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    ) : workspaceOutputFiles.length ? (
                      <div className="rounded-xl border border-dashed border-slate-300/90 bg-slate-50/70 px-3 py-6 text-center text-sm text-slate-500 dark:border-slate-700 dark:bg-slate-900/30 dark:text-slate-400">
                        {OUTPUT_CATEGORY_META[activeWorkspaceOutputCategory].empty}
                      </div>
                    ) : (
                      <div className="rounded-xl border border-dashed border-slate-300/90 bg-slate-50/70 px-3 py-6 text-center text-sm text-slate-500 dark:border-slate-700 dark:bg-slate-900/30 dark:text-slate-400">
                        暂无可展示文件。系统目录如 converted 已自动隐藏，请先上传数据或运行分析任务。
                      </div>
                    )}
                  </div>
                </div>
              </div>

              <div className="shrink-0 border-t border-gray-200 bg-slate-50/70 px-3 py-3 dark:border-gray-800 dark:bg-slate-950/30">
                <div className="flex flex-col gap-3 rounded-2xl border border-slate-200/90 bg-white/90 p-3 shadow-[0_10px_24px_rgba(15,23,42,0.06)] dark:border-slate-800 dark:bg-slate-950/70">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <span className="text-[11px] font-semibold text-slate-700 dark:text-slate-200">数据源选择（必选）</span>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 shrink-0 border-sky-200 px-2 text-[10px] text-sky-700 hover:bg-sky-50 dark:border-sky-900 dark:text-sky-300 dark:hover:bg-sky-950/40"
                      onClick={() => openDataSourcePicker(null)}
                    >
                      选择数据源
                    </Button>
                  </div>

                  <div className="flex min-h-[120px] flex-1 flex-col justify-center rounded-xl border border-dashed border-slate-300/90 bg-slate-50/70 p-2.5 dark:border-slate-700 dark:bg-slate-900/30">
                    {hasSelectedDataSource ? (
                      <div className="space-y-2">
                        {selectedDatabaseSources.length > 0 ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {selectedDatabaseSources.map((source) => (
                              <span
                                key={source.id}
                                className="rounded-full border border-cyan-200 bg-cyan-50 px-2 py-0.5 text-[10px] text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-300"
                                title={`${source.dbType.toUpperCase()} · ${source.label}`}
                              >
                                {source.label}
                              </span>
                            ))}
                          </div>
                        ) : null}
                        {hasWorkspaceDataSource ? (
                            <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300">
                              已上传文件 {workspaceDataSourceFiles.length} 个
                          </span>
                        ) : null}
                        {selectedDatabaseSources.length > 0 ? (
                          <p className="text-[10px] text-slate-500 dark:text-slate-400">
                            已完成数据源确认，本轮分析将按以上数据范围执行。
                          </p>
                        ) : null}
                      </div>
                    ) : (
                      <div className="space-y-1 text-[11px] leading-5 text-amber-700 dark:text-amber-300">
                        <p>当前尚未选择任何数据源。</p>
                        <p>发送分析要求时将自动弹出数据源选择窗口。</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
            )}
          </ResizablePanel>

          <ResizableHandle withHandle />

          {/* Middle Panel - Chat & Analysis */}
          <ResizablePanel defaultSize={middlePanelDefaultSize} minSize={25} className="min-h-0 min-w-0">
            <div className="flex flex-col min-h-0 min-w-0 h-full">
              {/* Header */}
              <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-gray-200 dark:border-gray-800 h-12 shrink-0 overflow-hidden">
                <div className="flex min-w-0 items-center gap-3 overflow-hidden">
                  <div className="flex min-w-0 items-center gap-2 overflow-hidden">
                    <h1 className="text-sm font-medium">观雨</h1>
                    {(isAnalyzing || runtimeAnalysisRun?.status === "running") && (
                      <RainStatusPill />
                    )}
                  </div>
                  <div className="hidden xl:flex shrink-0 items-center gap-2 text-xs text-gray-600 dark:text-gray-400">
                    <span>自动折叠</span>
                    <Switch
                      className="data-[state=unchecked]:bg-gray-200 data-[state=unchecked]:border data-[state=unchecked]:border-gray-300"
                      checked={autoCollapseEnabled}
                      onCheckedChange={(v: boolean) => {
                        setAutoCollapseEnabled(!!v);
                        if (typeof window !== "undefined") {
                          localStorage.setItem(
                            "autoCollapseEnabled",
                            (!!v).toString()
                          );
                        }
                        // 关闭自动折叠时，展开所有块
                        if (!v) {
                          setCollapsedSections({});
                          setManualLocks({});
                        }
                      }}
                    />
                  </div>
                  <div className="flex min-w-0 items-center gap-1 ml-2 overflow-x-auto scrollbar-none">
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 text-[11px] px-2 gap-1 border-blue-200 text-blue-600 hover:bg-blue-50 dark:border-blue-900 dark:text-blue-400"
                      onClick={() => isLoggedIn ? setShowSaveDialog(true) : setShowAuthModal(true)}
                    >
                      <Save className="h-3 w-3" />
                      保存
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 text-[11px] px-2 gap-1 border-purple-200 text-purple-600 hover:bg-purple-50 dark:border-purple-900 dark:text-purple-400"
                      onClick={() => isLoggedIn ? setShowProjectManager(true) : setShowAuthModal(true)}
                    >
                      <FolderOpen className="h-3 w-3" />
                      打开
                    </Button>
                    {/* 报告类型选择 */}
                    <Popover
                      open={showReportTypePicker}
                      onOpenChange={(open) => {
                        if (open) {
                          openReportTypePicker();
                        } else {
                          cancelReportTypePicker();
                        }
                      }}
                    >
                      <PopoverTrigger asChild>
                        <Button
                          variant="outline"
                          size="sm"
                          className="h-7 text-[11px] px-2 gap-1 border-green-200 text-green-600 hover:bg-green-50 dark:border-green-900 dark:text-green-400"
                        >
                          <FileText className="h-3 w-3" />
                          生成
                        </Button>
                      </PopoverTrigger>
                      <PopoverContent
                        align="start"
                        side="bottom"
                        sideOffset={8}
                        className="w-[240px] p-3 space-y-3"
                      >
                        <div className="text-[10px] text-gray-500 dark:text-gray-400 mb-2 font-medium">选择报告输出格式</div>
                        {REPORT_TYPE_OPTIONS.map(({ value, label }) => (
                          <label key={value} className="flex items-center gap-2 py-1.5 px-1 hover:bg-gray-50 dark:hover:bg-gray-800 rounded cursor-pointer">
                            <input
                              type="checkbox"
                              checked={pendingReportTypes.includes(value)}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setPendingReportTypes((prev) =>
                                    prev.includes(value) ? prev : [...prev, value]
                                  );
                                } else {
                                  setPendingReportTypes((prev) =>
                                    prev.filter((item) => item !== value)
                                  );
                                }
                              }}
                              className="rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                            />
                            <div className="flex min-w-0 items-center gap-2">
                              <span className="text-xs text-gray-700 dark:text-gray-300 uppercase font-mono">{value}</span>
                              <span className="text-[10px] text-gray-500 dark:text-gray-400">{label}</span>
                            </div>
                          </label>
                        ))}
                        <div className="text-[9px] text-gray-400 pt-2 border-t border-gray-100 dark:border-gray-800">
                          当前: {pendingReportTypes.map((type) => type.toUpperCase()).join(", ") || "未选择"}
                        </div>
                        <div className="flex justify-end gap-2">
                          <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={cancelReportTypePicker}>
                            取消
                          </Button>
                          <Button size="sm" className="h-7 text-[11px]" onClick={confirmReportTypePicker}>
                            确定
                          </Button>
                        </div>
                      </PopoverContent>
                    </Popover>

                    {/* 分析语言选择 */}
                    <Popover
                      open={showLanguagePicker}
                      onOpenChange={(open) => {
                        if (open) {
                          openLanguagePicker();
                        } else {
                          cancelLanguagePicker();
                        }
                      }}
                    >
                      <PopoverTrigger asChild>
                        <Button
                          variant="outline"
                          size="sm"
                          className="h-7 text-[11px] px-2 gap-1 border-sky-200 text-sky-600 hover:bg-sky-50 dark:border-sky-900 dark:text-sky-400"
                        >
                          <Languages className="h-3 w-3" />
                          语言
                        </Button>
                      </PopoverTrigger>
                      <PopoverContent
                        align="start"
                        side="bottom"
                        sideOffset={8}
                        className="w-[280px] p-3 space-y-3"
                      >
                        <div className="text-[10px] text-gray-500 dark:text-gray-400 mb-2 font-medium">选择分析与报告语言</div>
                        {ANALYSIS_LANGUAGE_OPTIONS.map((option) => (
                          <label
                            key={option.value}
                            className="flex items-start gap-2 py-1.5 px-1 hover:bg-gray-50 dark:hover:bg-gray-800 rounded cursor-pointer"
                          >
                            <input
                              type="radio"
                              name="analysis-language"
                              checked={pendingAnalysisLanguage === option.value}
                              onChange={() => setPendingAnalysisLanguage(option.value)}
                              className="mt-0.5 border-gray-300 text-blue-600 focus:ring-blue-500"
                            />
                            <span className="flex-1">
                              <span className="block text-xs text-gray-700 dark:text-gray-300 font-medium">{option.label}</span>
                              <span className="block text-[10px] text-gray-500 dark:text-gray-400 mt-0.5">{option.description}</span>
                            </span>
                          </label>
                        ))}
                        <div className="text-[9px] text-gray-400 pt-2 border-t border-gray-100 dark:border-gray-800">
                          当前: {getAnalysisLanguageLabel(pendingAnalysisLanguage)}
                        </div>
                        <div className="flex justify-end gap-2">
                          <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={cancelLanguagePicker}>
                            取消
                          </Button>
                          <Button size="sm" className="h-7 text-[11px]" onClick={confirmLanguagePicker}>
                            确定
                          </Button>
                        </div>
                      </PopoverContent>
                    </Popover>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 text-[11px] px-2 gap-1 border-cyan-200 text-cyan-600 hover:bg-cyan-50 dark:border-cyan-900 dark:text-cyan-400"
                      onClick={() => {
                        if (!isLoggedIn) {
                          setShowAuthModal(true);
                          return;
                        }
                        setShowCaseFindingWorkbench(true);
                        setCaseFindingConfigReloadToken((value) => value + 1);
                      }}
                    >
                      <Workflow className="h-3 w-3" />
                      观天数雨
                    </Button>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-8 w-8 p-0"
                        title="开启全新分析会话"
                      >
                        <RefreshCw className="h-4 w-4" />
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>开启全新分析？</AlertDialogTitle>
                        <AlertDialogDescription>
                          将清空当前聊天、服务端工作副本、运行轨迹以及本会话缓存上下文，并恢复数据分析智能体角色。已保存的模型、数据库配置和您本机工作空间的文件均保留。
                        </AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>取消</AlertDialogCancel>
                        <AlertDialogAction
                          onClick={createNewSession}
                          className="bg-blue-600 hover:bg-blue-700"
                        >
                          确认开启
                        </AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={toggleTheme}
                    className="h-8 w-8 p-0"
                  >
                    {mounted ? (
                      isDarkMode ? (
                        <Sun className="h-4 w-4" />
                      ) : (
                        <Moon className="h-4 w-4" />
                      )
                    ) : (
                      <Moon className="h-4 w-4" />
                    )}
                  </Button>
                </div>
              </div>

              {/* Step Navigator - Top Horizontal */}
              {(() => {
                const allSections = displayStepSections;

                if (allSections.length === 0) return null;
                const hasRunningStep = isTyping || allSections.some((section) => !section.isComplete);
                const fallbackActiveSection = allSections.find((section) => !section.isComplete)?.sectionKey || allSections[allSections.length - 1]?.sectionKey || "";
                const effectiveActiveSection = allSections.some((section) => section.sectionKey === activeSection)
                  ? activeSection
                  : fallbackActiveSection;

                return (
                  <div className="relative border-b border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-950 px-6 py-4 overflow-hidden">
                    {/* 背景装饰 */}
                    <div className="absolute inset-0 bg-gradient-to-r from-blue-50/50 via-purple-50/30 to-pink-50/50 dark:from-blue-950/20 dark:via-purple-950/10 dark:to-pink-950/20 pointer-events-none" />

                    <button
                      type="button"
                      className="relative text-xs text-gray-600 hover:text-gray-900 dark:text-gray-300 mb-1"
                      onClick={() => {
                        manualStepNavigationRef.current = false;
                        setActiveSection(allSections[allSections.length - 1]?.sectionKey || "");
                        scrollToBottom(true);
                      }}
                    >跟随最新环节</button>
                    <div
                      aria-label="分析环节导航"
                      ref={stepNavigatorRef}
                      onPointerDown={() => { manualStepNavigationRef.current = true; }}
                      onWheel={() => { manualStepNavigationRef.current = true; }}
                      className="relative flex items-center gap-1 overflow-x-auto pb-1 scrollbar-thin"
                    >
                      {allSections.map((section, idx) => {
                        const isActive = hasRunningStep && effectiveActiveSection === section.sectionKey;
                        const activeIdx = allSections.findIndex(
                          (s) => s.sectionKey === effectiveActiveSection
                        );
                        const isCompleted = !isActive && (section.isComplete || (!section.isComplete && activeIdx > idx));
                        const isPending = hasRunningStep && activeIdx < idx;

                        return (
                          <div
                            key={section.sectionKey}
                            className="flex items-center shrink-0"
                            ref={(el) => {
                              if (el) {
                                activeStepRefs.current.set(
                                  section.sectionKey,
                                  el
                                );
                              }
                            }}
                          >
                            {/* 步骤节点 */}
                            <button
                              onClick={() => {
                                if (section.targetSectionKey) {
                                  scrollToSection(section.targetSectionKey);
                                }
                              }}
                              className={`group relative flex flex-col items-center gap-1.5 px-2 py-1.5 rounded-lg transition-all duration-300 ${isActive
                                ? "scale-105"
                                : "hover:scale-102 hover:bg-gray-50 dark:hover:bg-gray-900/50"
                                }`}
                            >
                              {/* 圆圈容器 */}
                              <div className="relative">
                                {/* 脉动动画背景 */}
                                {isActive && (
                                  <div
                                    className="absolute inset-0 rounded-full bg-red-500 animate-ping opacity-20"
                                  />
                                )}

                                {/* 主圆圈 */}
                                <div
                                  className={`relative w-9 h-9 rounded-full flex items-center justify-center font-semibold text-base transition-all duration-500 ${isActive
                                    ? "bg-red-500 text-white shadow-lg shadow-red-500/45 ring-2 ring-offset-1 ring-red-400 ring-opacity-40 dark:ring-offset-gray-950"
                                    : isCompleted
                                      ? "bg-gradient-to-br from-green-400 to-green-600 text-white shadow-md shadow-green-500/30"
                                      : "bg-gradient-to-br from-gray-100 to-gray-200 dark:from-gray-800 dark:to-gray-700 border-2 border-gray-300 dark:border-gray-600 text-gray-400 dark:text-gray-500"
                                    } ${!isActive &&
                                    !isCompleted &&
                                    "group-hover:border-gray-400 dark:group-hover:border-gray-500 group-hover:shadow-md"
                                    }`}
                                >
                                  {/* 内容 */}
                                  {isCompleted ? (
                                    <Check className="w-4 h-4 animate-in zoom-in duration-300" />
                                  ) : (
                                    <span
                                      className={`text-base transition-transform duration-300 ${isActive
                                        ? "scale-110"
                                        : "group-hover:scale-105"
                                        }`}
                                    >
                                      {section.config.icon}
                                    </span>
                                  )}

                                  {/* 进度指示小点 */}
                                  {isActive && (
                                    <div className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 bg-white dark:bg-gray-950 rounded-full flex items-center justify-center">
                                      <div className="w-1.5 h-1.5 bg-red-500 rounded-full animate-pulse" />
                                    </div>
                                  )}
                                </div>
                              </div>

                              {/* 标签 */}
                              <div
                                className={`text-[11px] font-semibold whitespace-nowrap transition-all duration-300 ${isActive
                                  ? "text-red-600 dark:text-red-300 scale-105"
                                  : isCompleted
                                    ? section.label === "Answer"
                                      ? "text-blue-900 dark:text-blue-300"
                                      : "text-green-600 dark:text-green-400"
                                    : "text-gray-500 dark:text-gray-400 group-hover:text-gray-700 dark:group-hover:text-gray-300"
                                  }`}
                              >
                                {section.label}
                              </div>

                              {/* 序号 */}
                              <div
                                className={`absolute top-0 left-0 w-4 h-4 rounded-full flex items-center justify-center text-[9px] font-bold transition-all duration-300 ${isActive
                                  ? "bg-red-500 text-white shadow-sm"
                                  : isCompleted
                                    ? section.label === "Answer"
                                      ? "bg-blue-900 text-blue-50"
                                      : "bg-green-500 text-white"
                                    : "bg-gray-300 dark:bg-gray-600 text-gray-600 dark:text-gray-300"
                                  }`}
                              >
                                {idx + 1}
                              </div>
                            </button>

                            {/* 连接线 */}
                            {idx < allSections.length - 1 && (
                              <div className="relative w-16 h-1 mx-1">
                                {/* 背景轨道 */}
                                <div className="absolute inset-0 bg-gray-200 dark:bg-gray-700 rounded-full" />

                                {/* 进度条 */}
                                  <div
                                    className={`absolute inset-0 rounded-full transition-all duration-700 origin-left transform ${isCompleted || isActive
                                      ? "bg-gradient-to-r from-green-400 to-green-500 shadow-sm shadow-green-500/30"
                                      : "bg-transparent"
                                      } ${isActive ? "scale-x-50" : "scale-x-100"}`}
                                  />

                                {/* 流动动画 */}
                                {isActive && (
                                  <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white to-transparent opacity-50 animate-shimmer" />
                                )}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}

              {/* Chat Messages */}
              <div
                ref={messagesContainerRef}
                onScroll={(e) => {
                  const target = e.currentTarget;
                  const isBottom =
                    Math.abs(
                      target.scrollHeight - target.scrollTop - target.clientHeight
                    ) < 50;
                  stickToBottomRef.current = isBottom;
                }}
                className="flex-1 min-h-0 min-w-0 overflow-y-scroll overflow-x-hidden px-4 py-4 pr-5 space-y-6 scrollbar-auto"
              >
                {messages.map((message, msgIdx) => (
                  <ChatMessageItem
                    key={message.id}
                    message={message}
                    messageIndex={msgIdx}
                    isStreaming={
                      message.sender === "ai" && message.id === streamingMessageId
                    }
                    renderAssistant={renderMessageWithSections}
                    renderAssistantStreaming={renderMessageWithSectionsStreaming}
                  />
                ))}
                {/* 加载气泡已移除，改为仅按钮态提示 */}
                <div ref={messagesEndRef} />
              </div>

              <div className="shrink-0 border-t border-gray-200 bg-white dark:border-gray-800 dark:bg-black">
                <div className="p-4">
                  {isComposerCollapsed ? (
                    <div className="flex items-center justify-between gap-3 rounded-xl border border-emerald-100 bg-emerald-50/45 px-3 py-2 dark:border-emerald-900/60 dark:bg-emerald-950/20">
                      <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto scrollbar-none">
                        {historyInputs.length > 0 ? (
                          historyInputs.map((hist, idx) => (
                            <Button
                              key={idx}
                              variant="ghost"
                              size="sm"
                              onClick={() => {
                                setComposerHeightMode("auto");
                                setInputValue(hist);
                                setIsComposerCollapsed(false);
                              }}
                              className="h-7 min-w-7 shrink-0 rounded-full bg-white px-2 text-[11px] font-semibold text-emerald-700 shadow-sm hover:bg-emerald-100 dark:bg-emerald-950/70 dark:text-emerald-300 dark:hover:bg-emerald-900/70"
                            >
                              {idx + 1}
                            </Button>
                          ))
                        ) : (
                          <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-full bg-white px-2 text-[11px] font-semibold text-emerald-700 shadow-sm dark:bg-emerald-950/70 dark:text-emerald-300">
                            0
                          </span>
                        )}
                      </div>
                      <Button
                        variant="ghost"
                        size="sm"
                        title="展开输入框"
                        className={composerToggleButtonClass}
                        onClick={() => setIsComposerCollapsed(false)}
                      >
                        <ChevronDown className="h-4 w-4 rotate-180" />
                      </Button>
                    </div>
                  ) : (
                    <>
                      <div className="relative">
                        <div className="mb-2 flex items-center justify-between gap-3 px-1">
                          <button
                            type="button"
                            onMouseDown={startComposerResize}
                            onDoubleClick={restoreComposerAutoHeight}
                            className="group flex flex-1 items-center justify-center py-1"
                            title="拖拽调高或缩小输入框；双击恢复自适应高度"
                          >
                            <span className="h-1.5 w-16 rounded-full bg-gray-200 transition-colors group-hover:bg-emerald-300 dark:bg-gray-700 dark:group-hover:bg-emerald-700" />
                          </button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={restoreComposerAutoHeight}
                            className="h-7 px-2 text-[11px] text-emerald-700 hover:bg-emerald-50 hover:text-emerald-800 dark:text-emerald-300 dark:hover:bg-emerald-950/50 dark:hover:text-emerald-200"
                          >
                            {composerHeightMode === "manual" ? "恢复自适应" : "自适应中"}
                          </Button>
                        </div>
                        <Textarea
                          ref={composerTextareaRef}
                          value={inputValue}
                          onChange={handleComposerInputChange}
                          onPaste={handleComposerPaste}
                          aria-label="分析指令输入框"
                          title="分析指令输入框"
                          placeholder={conversationMode === "chat" ? "只是聊天：可以讨论系统功能、已选数据库结构或业务知识…" : "在此输入分析指令或提问..."}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" && !e.shiftKey) {
                              e.preventDefault();
                              handleSendMessage();
                            }
                          }}
                          rows={6}
                          style={{ height: `${composerHeight}px`, maxHeight: `${getComposerMaxHeight()}px` }}
                          className="min-h-[120px] resize-none overflow-y-auto rounded-lg border-gray-200 bg-white focus-visible:ring-1 dark:border-gray-700 dark:bg-black"
                        />
                      </div>

                      <div className="mt-3 flex flex-wrap items-end justify-between gap-3">
                        <div className="flex-1 overflow-x-auto scrollbar-none pr-1">
                          <div className="flex min-w-max items-center gap-1">
                            {historyInputs.length > 0 ? (
                              <>
                                <span className="mr-1 shrink-0 text-[10px] text-gray-400 dark:text-gray-600">历史:</span>
                                {historyInputs.map((hist, idx) => (
                                  <Button
                                    key={idx}
                                    variant="ghost"
                                    size="sm"
                                    onClick={() => {
                                      setComposerHeightMode("auto");
                                      setInputValue(hist);
                                    }}
                                    className="h-6 shrink-0 rounded-full bg-gray-100 px-2 text-[10px] text-gray-600 hover:bg-gray-200 dark:bg-gray-800 dark:text-gray-400 dark:hover:bg-gray-700"
                                  >
                                    {idx + 1}
                                  </Button>
                                ))}
                              </>
                            ) : null}
                          </div>
                        </div>

                        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
                          <Button variant="outline" size="sm" className="h-9 px-3" onClick={() => setShowUserWorkspace(true)} disabled={isTyping} title="连接本机目录，导入资料与自动保存成果">
                            <FolderOpen className="mr-2 h-4 w-4" />工作空间
                            {userWorkspace.writable && <span className="ml-2 h-2 w-2 rounded-full bg-emerald-500" aria-label="自动保存已启用" />}
                            {userWorkspace.syncItems.some(item => item.status === "error") && <span className="ml-2 text-xs text-destructive">同步失败</span>}
                            {userWorkspace.syncItems.some(item => item.status === "pending" || item.status === "saving") && <span className="ml-2 text-xs">保存中</span>}
                          </Button>
                          <span className="text-xs text-muted-foreground" role="status">{conversationMode === "chat" ? "只是聊天" : "数据分析智能体"}</span>
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <Button variant="outline" size="sm" className="h-9 w-9 p-0" aria-label="切换聊天或分析模式" title="切换聊天或分析模式" disabled={isTyping}>
                                <Plus className="h-4 w-4" />
                              </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end">
                              <DropdownMenuLabel>当前角色</DropdownMenuLabel>
                              <DropdownMenuItem onSelect={() => { setConversationMode("chat"); setShowTaskTreeDialog(false); setShowStallDialog(false); }}>
                                {conversationMode === "chat" ? <Check className="mr-2 h-4 w-4" /> : <span className="mr-2 w-4" />}只是聊天
                              </DropdownMenuItem>
                              <DropdownMenuItem onSelect={() => { setConversationMode("analysis"); setShowStallDialog(false); }}>
                                {conversationMode === "analysis" ? <Check className="mr-2 h-4 w-4" /> : <span className="mr-2 w-4" />}执行分析
                              </DropdownMenuItem>
                            </DropdownMenuContent>
                          </DropdownMenu>
                          <AlertDialog>
                            <AlertDialogTrigger asChild>
                              <Button
                                variant="outline"
                                size="sm"
                                title="清空聊天"
                                className="h-9 px-3"
                                disabled={isTyping}
                              >
                                <Eraser className="mr-2 h-4 w-4" />
                                清空
                              </Button>
                            </AlertDialogTrigger>
                            <AlertDialogContent>
                              <AlertDialogHeader>
                                <AlertDialogTitle>清空聊天？</AlertDialogTitle>
                                <AlertDialogDescription>
                                  将删除当前会话内的所有消息，仅保留欢迎提示。
                                </AlertDialogDescription>
                              </AlertDialogHeader>
                              <AlertDialogFooter>
                                <AlertDialogCancel>取消</AlertDialogCancel>
                                <AlertDialogAction
                                  onClick={clearChat}
                                  className="bg-red-600 hover:bg-red-700"
                                >
                                  确认清空
                                </AlertDialogAction>
                              </AlertDialogFooter>
                            </AlertDialogContent>
                          </AlertDialog>

                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <Button
                                variant="outline"
                                size="sm"
                                title="切换当前启用模型"
                                className="h-9 max-w-[180px] px-3"
                              >
                                <span
                                  className={`mr-2 h-2 w-2 shrink-0 rounded-full ${getModelDotClass(getModelConnectionDot(modelProviderConfig))}`}
                                />
                                <span className="truncate">
                                  {modelProviderConfig.label || modelProviderConfig.model || "选择模型"}
                                </span>
                                <ChevronDown className="ml-1.5 h-3.5 w-3.5 shrink-0 opacity-60" />
                              </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-64">
                              <DropdownMenuLabel className="flex flex-col gap-1">
                                <span className="text-sm font-medium">当前启用模型</span>
                                <span className="text-[11px] font-normal text-gray-500 dark:text-gray-400">
                                  仅展示已启用的分析模型，点击即可切换
                                </span>
                              </DropdownMenuLabel>
                              <DropdownMenuSeparator />
                              {(() => {
                                const saved = orderModelProviders(modelProviderLibrary);
                                const enabled = saved.filter((item) => isModelProviderEnabled(item));
                                if (enabled.length === 0) {
                                  return (
                                    <div className="px-2 py-3 text-center text-xs text-gray-400">
                                      暂无已启用模型，请在系统设置中配置并启用。
                                    </div>
                                  );
                                }
                                return enabled.map((item) => {
                                  const dot = getModelConnectionDot(item);
                                  const active = item.id === modelProviderConfig.id;
                                  return (
                                    <DropdownMenuItem
                                      key={item.id}
                                      onClick={() => handleSwitchActiveModel(item.id)}
                                      className="flex items-center gap-2"
                                    >
                                      <span className={`h-2 w-2 shrink-0 rounded-full ${getModelDotClass(dot)}`} />
                                      <span className="min-w-0 flex-1 truncate">
                                        {item.label || item.model || item.id}
                                      </span>
                                      {active ? <Check className="h-4 w-4 shrink-0 text-cyan-600 dark:text-cyan-400" /> : null}
                                    </DropdownMenuItem>
                                  );
                                });
                              })()}
                            </DropdownMenuContent>
                          </DropdownMenu>

                          {isTyping ? (
                            <Button
                              size="sm"
                              onClick={stopGeneration}
                              className="h-9 w-[108px] rounded-md border border-red-200 bg-red-50 px-4 text-red-600 hover:bg-red-100 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-400"
                            >
                              <Square className="mr-2 h-4 w-4 fill-current" />
                              停止
                            </Button>
                          ) : (
                            <Button
                              onClick={() => handleSendMessage()}
                              size="sm"
                              disabled={!inputValue.trim()}
                              className="h-9 w-[108px] bg-black px-4 text-white hover:bg-gray-800 dark:bg-white dark:text-black dark:hover:bg-gray-200"
                            >
                              <Send className="mr-2 h-4 w-4" />
                              发送
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            title="收起到底边"
                            className={composerToggleButtonClass}
                            onClick={() => setIsComposerCollapsed(true)}
                          >
                            <ChevronDown className="h-4 w-4" />
                          </Button>
                        </div>
                      </div>
                    </>
                  )}
                </div>
              </div>
            </div>
          </ResizablePanel>

          <ResizableHandle withHandle />

          {/* Right Panel - Analysis Process */}
          <ResizablePanel
            defaultSize={isRightPanelDocked ? RIGHT_PANEL_DOCKED_DEFAULT_SIZE : 25}
            minSize={isRightPanelDocked ? RIGHT_PANEL_DOCKED_MIN_SIZE : 20}
            className="min-h-0 min-w-0"
          >
            {isRightPanelDocked ? (
              <div className="flex h-full flex-col items-center justify-between border-l border-gray-200 bg-white px-2.5 py-3 dark:border-gray-800 dark:bg-black">
                <div className="flex flex-col items-center gap-3">
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailToggleButtonClass}
                    title="展开右侧面板"
                    onClick={() => setIsRightPanelDocked(false)}
                  >
                    <PanelRightOpen className="h-5 w-5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    onClick={() => {
                      setIsRightPanelDocked(false);
                      setShowSettingsDialog(true);
                    }}
                    title="策略与技能"
                  >
                    <Bot className="h-5 w-5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={dockedRailButtonClass}
                    onClick={() => {
                      setIsRightPanelDocked(false);
                      setShowYutuPanel(true);
                      loadYutuHtml();
                    }}
                    title="雨途斩棘录"
                  >
                    <BookOpen className="h-5 w-5" />
                  </Button>
                  {showCodeEditor ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      className={dockedRailButtonClass}
                      onClick={() => setIsRightPanelDocked(false)}
                      title="返回代码面板"
                    >
                      <Code2 className="h-5 w-5" />
                    </Button>
                  ) : null}
                </div>

                <div className="flex flex-col items-center gap-2 rounded-[20px] border border-gray-200 bg-gray-50 px-3 py-3 shadow-[0_10px_24px_rgba(15,23,42,0.06)] dark:border-gray-700 dark:bg-gray-900/60">
                  <span
                    className={cn(
                      "h-2.5 w-2.5 rounded-full",
                      isAnalyzing
                        ? "bg-emerald-500 animate-pulse"
                        : runtimeAnalysisEvents.length > 0
                          ? "bg-sky-500"
                          : "bg-slate-400"
                    )}
                    title={
                      isAnalyzing
                        ? "分析进行中"
                        : runtimeAnalysisEvents.length > 0
                          ? "已有分析轨迹"
                          : "暂无分析轨迹"
                    }
                  />
                </div>
              </div>
            ) : (
              <div className="flex h-full min-h-0 flex-col bg-gray-50 dark:bg-gray-900">
                <div className="flex shrink-0 items-center justify-between border-b border-gray-200 px-4 py-2 dark:border-gray-800">
                  <div className="flex items-center gap-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      className={panelToggleButtonClass}
                      title="收起为工具栏"
                      onClick={() => setIsRightPanelDocked(true)}
                    >
                      <PanelRightClose className="h-[18px] w-[18px]" />
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setShowSettingsDialog(true)}
                      className="h-7 px-2 text-[11px]"
                      title="策略与技能"
                    >
                      <Bot className="mr-1 h-3.5 w-3.5" />
                      策略与技能
                    </Button>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setShowYutuPanel(true);
                        loadYutuHtml();
                      }}
                      className="h-6 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                      title="雨途斩棘录 - 错误修正记录"
                    >
                      <BookOpen className="mr-1 h-3.5 w-3.5" />
                      <span>雨途斩棘录</span>
                    </Button>
                    {isLoggedIn ? (
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-6 px-2 text-xs text-gray-600 hover:text-gray-800 dark:text-gray-300 dark:hover:text-gray-100"
                            title="账号中心"
                          >
                            <User className="mr-1 h-3.5 w-3.5" />
                            <span className="max-w-[120px] truncate">{currentUser}</span>
                            <ChevronDown className="ml-1 h-3.5 w-3.5" />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-56">
                          <DropdownMenuLabel className="flex flex-col gap-1">
                            <span className="text-[11px] text-gray-500 dark:text-gray-400">已登录账号</span>
                            <span className="text-sm font-medium text-gray-900 dark:text-gray-100">{currentUser}</span>
                          </DropdownMenuLabel>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem onClick={() => setShowAccountDetailsDialog(true)}>
                            <User className="mr-2 h-4 w-4" />
                            账号详情
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => {
                            setCurrentPasswordInput("");
                            setNewPasswordInput("");
                            setConfirmPasswordInput("");
                            setShowChangePasswordDialog(true);
                          }}>
                            <KeyRound className="mr-2 h-4 w-4" />
                            修改密码
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => {
                            setSystemSettingsTab("history");
                            setShowSystemSettings(true);
                          }}>
                            <History className="mr-2 h-4 w-4" />
                            帐号使用记录
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => setShowAboutDialog(true)}>
                            <Info className="mr-2 h-4 w-4" />
                            关于
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem variant="destructive" onClick={handleLogout}>
                            <LogOut className="mr-2 h-4 w-4" />
                            退出登录
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    ) : null}
                    {showCodeEditor ? (
                      <div className="flex gap-2">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setShowCodeEditor(false);
                            setCodeEditorContent("");
                            setSelectedCodeSection("");
                          }}
                          className="h-6 px-2 text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                        >
                          Close
                        </Button>
                        <Button
                          size="sm"
                          onClick={executeCode}
                          disabled={!codeEditorContent || isExecutingCode}
                          className="h-6 bg-black px-3 text-xs text-white dark:bg-white dark:text-black"
                        >
                          {isExecutingCode ? "Running..." : "Run"}
                        </Button>
                      </div>
                    ) : null}
                  </div>
                </div>

                {!showCodeEditor && conversationMode === "chat" ? (
                  <div className="p-4 text-sm leading-7 text-muted-foreground">当前为“只是聊天”。可以了解系统功能及已选数据源的已保存结构、数据字典和离线知识；不会执行查询、代码或生成风险分析任务。需要取数和编制报告时，请切换“执行分析”。</div>
                ) : !showCodeEditor ? (
                  <AnalysisRuntimeSidebar
                    run={runtimeAnalysisRun}
                    events={runtimeAnalysisEvents}
                    loading={isLoadingRuntimeAnalysisTrace}
                    isAnalyzing={isAnalyzing}
                    streamActivityKey={messages.filter(message => message.sender === "ai" && !message.localOnly).slice(-1).map(message => `${message.id}:${message.content.length}`).join("")}
                    onOpenFullHistory={() => {
                      setSystemSettingsTab("history");
                      setShowSystemSettings(true);
                    }}
                  />
                ) : (
                  <div
                    className="editor-container flex flex-1 min-h-0 flex-col overflow-hidden p-4"
                    style={{ ["--editor-height" as string]: `${editorHeight}%` }}
                  >
                    <div className="flex h-[var(--editor-height)] min-h-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white dark:border-gray-700 dark:bg-black">
                      <div className="shrink-0 border-b border-gray-200 bg-gray-50 px-3 py-2 dark:border-gray-700 dark:bg-gray-800">
                        <span className="font-mono text-xs text-gray-500">python</span>
                      </div>
                      <div className="flex-1 min-h-0">
                        <Editor
                          height="100%"
                          defaultLanguage="python"
                          value={codeEditorContent}
                          onChange={(value) => setCodeEditorContent(value || "")}
                          theme={isDarkMode ? "vs-dark" : "light"}
                          options={{
                            fontSize: 14,
                            fontFamily:
                              "var(--font-mono), 'Courier New', monospace",
                            lineNumbers: "on",
                            minimap: { enabled: false },
                            scrollBeyondLastLine: false,
                            automaticLayout: true,
                            tabSize: 4,
                            insertSpaces: true,
                            wordWrap: "on",
                            folding: true,
                            lineDecorationsWidth: 10,
                            lineNumbersMinChars: 3,
                            glyphMargin: false,
                            selectOnLineNumbers: true,
                            roundedSelection: false,
                            readOnly: false,
                            cursorStyle: "line",
                            smoothScrolling: true,
                            formatOnPaste: true,
                            formatOnType: true,
                            suggestOnTriggerCharacters: true,
                            acceptSuggestionOnEnter: "on",
                            tabCompletion: "on",
                            scrollbar: {
                              vertical: "visible",
                              verticalScrollbarSize: 10,
                            },
                          }}
                          loading={
                            <div className="flex h-full items-center justify-center">
                              <div className="text-muted-foreground flex items-center gap-2">
                                <div className="h-4 w-4 animate-spin rounded-full border-2 border-blue-500 border-t-transparent"></div>
                                <span className="text-sm">加载编辑器...</span>
                              </div>
                            </div>
                          }
                        />
                      </div>
                    </div>

                    <div
                      className="group flex h-2 cursor-row-resize items-center justify-center bg-gray-100 hover:bg-gray-200 dark:bg-gray-800 dark:hover:bg-gray-700"
                      onMouseDown={handleMouseDown}
                    >
                      <div className="h-1 w-8 rounded bg-gray-300 group-hover:bg-gray-400 dark:bg-gray-600 dark:group-hover:bg-gray-500"></div>
                    </div>

                    <div className="flex h-[calc(100%-var(--editor-height))] min-h-0 flex-col overflow-hidden rounded-lg border border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-900">
                      <div className="shrink-0 border-b border-gray-200 bg-gray-50 px-3 py-2 dark:border-gray-700 dark:bg-gray-800">
                        <span className="font-mono text-xs text-gray-500 dark:text-gray-400">Output</span>
                      </div>
                      <div className="flex-1 min-h-0 overflow-auto bg-white p-3 font-mono text-sm text-gray-800 dark:bg-black dark:text-gray-200">
                        {codeExecutionResult ? (
                          <div>
                            <div className="mb-1 text-gray-500 dark:text-gray-400">$ python main.py</div>
                            <pre className="whitespace-pre-wrap text-gray-800 dark:text-gray-200">
                              {codeExecutionResult}
                            </pre>
                            <div className="mt-2 flex items-center">
                              <span className="text-gray-500 dark:text-gray-400">$</span>
                              <span className="ml-1 h-4 w-2 animate-pulse bg-gray-400 dark:bg-gray-500"></span>
                            </div>
                          </div>
                        ) : (
                          <div className="italic text-gray-400 dark:text-gray-500">
                            Run code to see output...
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </ResizablePanel>
        </ResizablePanelGroup>
      </div>
      {contextPos && contextTarget && (
        <div
          className="fixed z-50 bg-card border border-gray-200 dark:border-gray-700 rounded shadow-sm text-sm"
          style={{ left: contextPos.x, top: contextPos.y, minWidth: 180 }}
          onMouseLeave={closeContext}
        >
          {/* 生成文件专属：移动到普通文件区 */}
          {!contextTarget.is_dir &&
            contextTarget.path.startsWith("generated/") && (
              <button
                className="block w-full text-left px-3 py-2 hover:bg-gray-50 dark:hover:bg-gray-800"
                onClick={async () => {
                  await moveToDir(contextTarget.path, "");
                  closeContext();
                }}
              >
                移动到普通文件区
              </button>
            )}
          {!contextTarget.is_dir && (
            <button
              className="block w-full text-left px-3 py-2 hover:bg-gray-50 dark:hover:bg-gray-800"
              onClick={() => {
                openNode(contextTarget);
                closeContext();
              }}
            >
              预览
            </button>
          )}
          {!contextTarget.is_dir && contextTarget.download_url && (
            <a
              className="block px-3 py-2 hover:bg-gray-50 dark:hover:bg-gray-800"
              href={normalizeWorkspaceFileUrl(contextTarget.download_url)}
              download={contextTarget.name}
              onClick={closeContext}
            >
              下载
            </a>
          )}
          <button
            className="block w-full text-left px-3 py-2 hover:bg-gray-50 dark:hover:bg-gray-800"
            onClick={() => {
              copyToClipboard(contextTarget.path)
                .then((ok) =>
                  toast({
                    description: ok ? "已复制路径" : "复制失败",
                    variant: ok ? undefined : "destructive",
                  })
                )
                .catch(() =>
                  toast({ description: "复制失败", variant: "destructive" })
                );
              closeContext();
            }}
          >
            复制路径
          </button>
          {!contextTarget.is_dir && (
            <button
              className="block w-full text-left px-3 py-2 text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20"
              onClick={() => {
                setDeleteConfirmPath(contextTarget.path);
                setDeleteIsDir(false);
              }}
            >
              删除文件
            </button>
          )}
          {contextTarget.is_dir && contextTarget.name === "generated" && (
            <button
              className="block w-full text-left px-3 py-2 text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20"
              onClick={() => {
                setDeleteConfirmPath(contextTarget.path);
                setDeleteIsDir(true);
              }}
            >
              删除文件夹
            </button>
          )}
        </div>
      )}
      {/* 全局删除确认弹窗 */}
      {/* 右键移动操作已集成到主菜单顶部，移除单独浮层 */}

      {/* 全局删除确认弹窗 */}
      <AlertDialog
        open={!!deleteConfirmPath}
        onOpenChange={(o) => !o && setDeleteConfirmPath(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {deleteIsDir ? "确认删除文件夹？" : "确认删除文件？"}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {deleteIsDir
                ? "此操作不可撤销，将删除该文件夹及其所有内容。"
                : "此操作不可撤销，将从 workspace 中移除此文件。"}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel onClick={() => setDeleteConfirmPath(null)}>
              取消
            </AlertDialogCancel>
            <AlertDialogAction
              className="bg-red-600 hover:bg-red-700"
              onClick={async () => {
                if (deleteConfirmPath) {
                  if (deleteIsDir) {
                    await deleteDir(deleteConfirmPath);
                  } else {
                    await deleteFile(deleteConfirmPath);
                  }
                }
                setDeleteConfirmPath(null);
                closeContext();
              }}
            >
              确认删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>


      {/* 文件预览弹窗 */}
      <Dialog open={isPreviewOpen} onOpenChange={(open) => {
        if (!open) previewRequestRef.current += 1;
        setIsPreviewOpen(open);
      }}>
        <DialogContent
          style={{
            width: "90vw",
            height: "90vh",
            maxWidth: "90vw",
            maxHeight: "90vh",
          }}
          className=" p-0 overflow-hidden flex flex-col"
        >
          <DialogHeader className="px-4 py-3 border-b border-gray-200 dark:border-gray-800">
            <DialogTitle className="text-sm font-medium truncate">
              {previewTitle}
            </DialogTitle>
            <DialogDescription className="sr-only">
              预览当前工作区文件内容，支持图片、PDF、Word、PPT、Excel 与文本文件查看。
            </DialogDescription>
          </DialogHeader>
          <div
            ref={previewScrollRef}
            className="w-full flex-1 min-h-0 overflow-auto"
          >
            {previewLoading ? (
              <div className="h-full flex items-center justify-center text-sm text-gray-500">
                Loading...
              </div>
            ) : previewType === "office" && isPreviewOpen ? (
              <OfficeFilePreview key={`${sessionId}:${previewContent}`} title={previewTitle} downloadUrl={previewDownloadUrl} sessionId={sessionId} authorization={getAnalysisHistoryAuthHeaders().Authorization || ""} />
            ) : previewType === "image" ? (
              <div className="p-4 h-full flex items-center justify-center">
                <img
                  src={previewContent}
                  alt={previewTitle}
                  className="max-w-full max-h-full object-contain"
                />
              </div>
            ) : previewType === "pdf" ? (
              <iframe
                src={previewContent}
                title={previewTitle?.trim() || "文件预览"}
                aria-label={previewTitle?.trim() || "文件预览"}
                className="w-full h-full"
              />
            ) : previewType === "dataset" ? (
              <pre className="h-full overflow-auto p-4 text-sm whitespace-pre" aria-label="数据集受限样本预览">{previewContent}</pre>
            ) : previewType === "text" ? (
              <div className="h-full min-h-0 p-2">
                <div className="h-full min-h-0 border border-gray-200 dark:border-gray-800 rounded-lg overflow-hidden">
                  <div className="h-full min-h-0">
                    <Editor
                      height="100%"
                      defaultLanguage={guessLanguageByExtension(
                        previewTitle.split(".").pop() || "text"
                      )}
                      language={guessLanguageByExtension(
                        previewTitle.split(".").pop() || "text"
                      )}
                      value={previewContent}
                      theme={isDarkMode ? "vs-dark" : "light"}
                      options={{
                        readOnly: true,
                        wordWrap: "on",
                        minimap: { enabled: false },
                        scrollBeyondLastLine: false,
                        fontFamily:
                          "var(--font-mono), 'Courier New', monospace",
                        fontSize: 14,
                        lineNumbers: "on",
                        automaticLayout: true,
                      }}
                    />
                  </div>
                </div>
              </div>
            ) : previewType === "binary" ? (
              <div className="h-full flex items-center justify-center p-6">
                <div className="max-w-md text-center">
                  <div className="text-sm text-gray-600 dark:text-gray-300">
                    当前文件类型不适合直接文本预览。
                  </div>
                  <div className="mt-2 text-xs text-gray-500">
                    请下载文件，或在系统关联程序中打开查看。
                  </div>
                  <div className="mt-4">
                    <a
                      className="inline-flex items-center rounded-md bg-gray-900 px-3 py-2 text-sm text-white hover:bg-gray-700 dark:bg-gray-100 dark:text-gray-900 dark:hover:bg-gray-300"
                      href={previewDownloadUrl || previewContent}
                      target="_blank"
                      rel="noreferrer"
                    >
                      下载/打开文件
                    </a>
                  </div>
                </div>
              </div>
            ) : (
              <div className="p-4">
                <div className="text-xs text-gray-500 mb-2">
                  无法识别类型，尝试以文本方式预览：
                </div>
                <div className="border border-gray-200 dark:border-gray-800 rounded-lg overflow-hidden">
                  <SyntaxHighlighter
                    language={guessLanguageByExtension(
                      previewTitle.split(".").pop() || "text"
                    )}
                    style={isDarkMode ? oneDark : oneLight}
                    customStyle={{ margin: 0 }}
                    codeTagProps={{
                      style: {
                        fontFamily: "var(--font-mono)",
                        fontSize: "0.875rem",
                      },
                    }}
                  >
                    {previewContent}
                  </SyntaxHighlighter>
                </div>
                <div className="mt-3 text-xs text-gray-500">
                  如显示异常，
                  <a
                    className="underline"
                    href={previewDownloadUrl || previewContent}
                    target="_blank"
                    rel="noreferrer"
                  >
                    点击下载/打开
                  </a>
                </div>
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* 多数据源选择弹窗 */}
      <Dialog
        open={showDataSourceDialog}
        onOpenChange={(open) => {
          if (!open) {
            cancelDataSourcePicker();
          } else {
            setShowDataSourceDialog(true);
          }
        }}
      >
        <DialogContent className="max-w-[620px]">
          <DialogHeader>
            <DialogTitle>选择本轮分析数据源</DialogTitle>
            <DialogDescription>
              检测到你已配置多个数据库连接。请为本轮分析选择一个或多个数据库数据源。
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 max-h-[320px] overflow-auto pr-1">
            {savedDbConnections.map((connection) => {
              const checked = pendingDataSourceSelection.selectedDbSourceIds.includes(connection.id);
              return (
                <label
                  key={connection.id}
                  className="flex items-start gap-3 rounded-md border border-gray-200 dark:border-gray-700 p-3 cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-900/40"
                >
                  <Checkbox
                    checked={checked}
                    onCheckedChange={(nextChecked) => {
                      setPendingDataSourceSelection((prev) => {
                        const ids = new Set(prev.selectedDbSourceIds);
                        if (nextChecked) {
                          ids.add(connection.id);
                        } else {
                          ids.delete(connection.id);
                        }
                        return {
                          ...prev,
                          selectedDbSourceIds: Array.from(ids),
                        };
                      });
                    }}
                  />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium text-gray-800 dark:text-gray-100 break-all">
                      {connection.label}
                    </div>
                    <div className="text-xs text-gray-500 dark:text-gray-400 mt-1 break-all">
                      类型: {connection.dbType.toUpperCase()} | 用户: {connection.config.user || "(未填写)"}
                    </div>
                  </div>
                </label>
              );
            })}
          </div>
          <div className="rounded-md border border-dashed border-gray-300 dark:border-gray-700 p-3 text-xs text-gray-600 dark:text-gray-300">
            文件数据源状态: {hasWorkspaceDataSource ? "已检测到已上传文件，可与数据库联合分析或单独分析。" : "当前未检测到已上传文件。"}
          </div>
          <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs leading-5 text-gray-500 dark:border-slate-800 dark:bg-slate-900/40 dark:text-gray-400">
            数据库表结构上下文已迁移至「系统设置 → 数据字典 → 当前可用数据知识」，按需生成与检索，无需在每次分析前全量生成。
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" onClick={cancelDataSourcePicker}>取消</Button>
            <Button onClick={confirmDataSourcePicker}>开始分析</Button>
          </div>
        </DialogContent>
      </Dialog>

      <AlertDialog open={showModelConfigAlert} onOpenChange={setShowModelConfigAlert}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>请先配置 AI 模型</AlertDialogTitle>
            <AlertDialogDescription>
              {isCpuOnlyStartupMode
                ? "当前服务以 ONLY CPU 模式启动，本地模型已禁用。请先在系统设置中配置远程 API 模型地址、模型名称，以及对应的 API Key。"
                : "当前模型配置不完整，暂时无法开始分析任务。请先在系统设置中补全模型地址、模型名称，以及需要时的 API Key。"}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>稍后再说</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                setShowModelConfigAlert(false);
                setSystemSettingsTab("model");
                setShowSystemSettings(true);
              }}
            >
              去配置模型
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* 模型长时间无反馈卡住对话框 */}
      <AlertDialog open={showStallDialog} onOpenChange={setShowStallDialog}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>模型响应超时</AlertDialogTitle>
            <AlertDialogDescription>
              远端模型已超过 120 秒未返回任何内容，分析可能已经卡住。
              您可以选择「取消」中止当前任务，或选择「重试」保持当前会话与已完成进度，从上一次中断的位置继续分析。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel onClick={cancelStalledAnalysis}>取消</AlertDialogCancel>
            <AlertDialogAction
              className="bg-blue-600 hover:bg-blue-700"
              onClick={retryStalledAnalysis}
            >
              重试
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>


      {/* 交互式任务选择对话框 */}
      <TaskTreeDialog
        open={showTaskTreeDialog}
        onOpenChange={setShowTaskTreeDialog}
        taskTreeData={taskTreeData}
        language={analysisLanguage}
        selectedTasks={selectedTasks}
        toggleTask={toggleTask}
        selectAllTasks={selectAllTasks}
        deselectAllTasks={deselectAllTasks}
        onAddTasks={addTasks}
        onMoveTask={moveTaskInTreeData}
        onPromoteTask={promoteTaskInTreeData}
        onDemoteTask={demoteTaskInTreeData}
        onConfirm={handleConfirmTaskSelection}
      />

      {/* 保存快照弹窗 */}
      <ProjectSaveDialog
        showSaveDialog={showSaveDialog}
        setShowSaveDialog={setShowSaveDialog}
        projectName={projectName}
        setProjectName={setProjectName}
        userProjects={userProjects.map((p: any) => ({ id: p.id, name: p.name }))}
        onSave={() => saveProject(false)}
        saveConfirmOpen={saveConfirmOpen}
        setSaveConfirmOpen={setSaveConfirmOpen}
        setPendingSaveData={setPendingSaveData}
        onConfirmOverwrite={() => saveProject(true)}
      />

      {/* 项目中心弹窗 */}
      <ProjectManagerDialog
        open={showProjectManager}
        onOpenChange={setShowProjectManager}
        userProjects={userProjects}
        onLoad={loadProject}
        onDelete={deleteProject}
        onExport={exportProject}
        exportingProjectId={exportingProjectId}
      />

      {/* 退出登录确认弹窗 */}
      <LogoutConfirmDialog
        open={showLogoutConfirm}
        onOpenChange={setShowLogoutConfirm}
        onConfirm={performLogout}
      />

      <AboutDialog open={showAboutDialog} onOpenChange={setShowAboutDialog} />
      <UserWorkspaceDialog key={currentUser || "anonymous"} open={showUserWorkspace} onOpenChange={setShowUserWorkspace} workspace={userWorkspace} onImport={importUserWorkspaceFiles} />
      <Dialog open={showAccountDetailsDialog} onOpenChange={setShowAccountDetailsDialog}>
        <DialogContent className="sm:max-w-[520px]">
          <DialogHeader>
            <DialogTitle>账号详情</DialogTitle>
            <DialogDescription>
              查看当前登录账号的基础信息与工作台状态。
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-3 py-2 text-sm text-gray-700 dark:text-gray-200">
            <div className="grid grid-cols-[92px_1fr] gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 dark:border-gray-800 dark:bg-gray-900/60">
              <span className="text-gray-500 dark:text-gray-400">用户名</span>
              <span className="font-medium">{currentUser}</span>
            </div>
            <div className="grid grid-cols-[92px_1fr] gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 dark:border-gray-800 dark:bg-gray-900/60">
              <span className="text-gray-500 dark:text-gray-400">登录状态</span>
              <span className="font-medium text-emerald-600 dark:text-emerald-400">已登录</span>
            </div>
            <div className="grid grid-cols-[92px_1fr] gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 dark:border-gray-800 dark:bg-gray-900/60">
              <span className="text-gray-500 dark:text-gray-400">会话编号</span>
              <span className="font-medium break-all">{sessionId}</span>
            </div>
            <div className="grid grid-cols-[92px_1fr] gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 dark:border-gray-800 dark:bg-gray-900/60">
              <span className="text-gray-500 dark:text-gray-400">消息数量</span>
              <span className="font-medium">{messages.length} 条</span>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={showChangePasswordDialog} onOpenChange={setShowChangePasswordDialog}>
        <DialogContent className="sm:max-w-[520px]">
          <DialogHeader>
            <DialogTitle>修改密码</DialogTitle>
            <DialogDescription>
              输入当前密码和新密码，提交后立即生效。
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-2">
              <label className="text-sm font-medium text-gray-700 dark:text-gray-200">当前密码</label>
              <Input
                type="password"
                value={currentPasswordInput}
                onChange={(event) => setCurrentPasswordInput(event.target.value)}
                placeholder="请输入当前密码"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm font-medium text-gray-700 dark:text-gray-200">新密码</label>
              <Input
                type="password"
                value={newPasswordInput}
                onChange={(event) => setNewPasswordInput(event.target.value)}
                placeholder="至少 8 位"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm font-medium text-gray-700 dark:text-gray-200">确认新密码</label>
              <Input
                type="password"
                value={confirmPasswordInput}
                onChange={(event) => setConfirmPasswordInput(event.target.value)}
                placeholder="再次输入新密码"
              />
            </div>
            <div className="flex items-center justify-end gap-2 pt-1">
              <Button variant="outline" onClick={() => setShowChangePasswordDialog(false)} disabled={isChangingPassword}>
                取消
              </Button>
              <Button onClick={() => void submitPasswordChange()} disabled={isChangingPassword}>
                {isChangingPassword ? "提交中..." : "确认修改"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* 雨途斩棘录面板 */}
      <YutuPanel
        open={showYutuPanel}
        onOpenChange={setShowYutuPanel}
        currentUser={currentUser}
        yutuViewAsRegular={yutuViewAsRegular}
        setYutuViewAsRegular={setYutuViewAsRegular}
        onInitYutu={initYutu}
        onOrganizeNotes={organizeYutuNotes}
        isOrganizing={isOrganizing}
        organizingProgress={organizingProgress}
        organizeProgressPercent={organizeProgressPercent}
        onOpenBackupRestore={() => {
          loadBackups();
          setShowBackupRestore(true);
        }}
        yutuRecords={yutuRecords}
        searchKeyword={searchKeyword}
        setSearchKeyword={setSearchKeyword}
        loadYutuRecords={loadYutuRecords}
        yutuHtmlContent={yutuHtmlContent}
        onDeleteRecord={handleDeleteYutuRecord}
        panelRef={yutuPanelRef}
      />

      {/* 备份与恢复对话框 */}
      <BackupRestoreDialog
        open={showBackupRestore}
        onOpenChange={setShowBackupRestore}
        backups={backups}
        selectedBackup={selectedBackup}
        onSelectBackup={setSelectedBackup}
        backupName={backupName}
        onBackupNameChange={setBackupName}
        restoreMode={restoreMode}
        onRestoreModeChange={setRestoreMode}
        isCreatingBackup={isCreatingBackup}
        onCreateBackup={createBackup}
        onDeleteBackup={deleteBackupFile}
        onRestore={restoreBackup}
      />

      {/* 系统设置弹窗 */}
      <SimpleSettingsDialog
        open={showSettingsDialog}
        onOpenChange={setShowSettingsDialog}
        modelVersion={modelVersion}
        setModelVersion={setModelVersion}
        startupDefaultModelVersion={resolveDefaultModelVersion(startupMode)}
        analysisMode={analysisMode}
        setAnalysisMode={setAnalysisMode}
        analysisStrategy={analysisStrategy}
        setAnalysisStrategy={setAnalysisStrategy}
        temperature={temperature}
        setTemperature={setTemperature}
        principles={{
          selfCorrectionEnabled,
          shortTestEnabled,
          taskDecompositionEnabled,
          explainabilityEnabled,
          efficientProcessingEnabled,
          deadLoopDetectionEnabled,
        }}
        onPrincipleChange={(key, checked) => {
          const setters: Record<string, (v: boolean) => void> = {
            selfCorrectionEnabled: setSelfCorrectionEnabled,
            shortTestEnabled: setShortTestEnabled,
            taskDecompositionEnabled: setTaskDecompositionEnabled,
            explainabilityEnabled: setExplainabilityEnabled,
            efficientProcessingEnabled: setEfficientProcessingEnabled,
            deadLoopDetectionEnabled: setDeadLoopDetectionEnabled,
          };
          setters[key]?.(checked);
          localStorage.setItem(key, checked ? "true" : "false");
        }}
        knowledgeBaseEnabled={knowledgeBaseEnabled}
        setKnowledgeBaseEnabled={setKnowledgeBaseEnabled}
      />

      {/* 编辑/删除记录由 KnowledgeSettingsDialog 内部管理 */}
      <KnowledgeSettingsDialog
        showKnowledgeSettings={showKnowledgeSettings}
        setShowKnowledgeSettings={setShowKnowledgeSettings}
        knowledgeBaseEnabled={knowledgeBaseEnabled}
        setKnowledgeBaseEnabled={setKnowledgeBaseEnabled}
        currentUser={currentUser}
        showEditDialog={showEditDialog}
        setShowEditDialog={setShowEditDialog}
        editRecord={editRecord}
        setEditRecord={setEditRecord}
        showDeleteConfirm={showDeleteConfirm}
        setShowDeleteConfirm={setShowDeleteConfirm}
        onUpdateRecord={handleUpdateYutuRecord}
        onDeleteRecord={handleDeleteYutuRecord}
      />

      {/* 智能体介绍对话框 */}
      <AgentIntroDialog open={showAgentIntro} onOpenChange={setShowAgentIntro} />

      {/* 风调雨顺 - 过程指导对话框 */}
      <SideGuidanceDialog
        open={sideGuidanceOpen}
        onOpenChange={setSideGuidanceOpen}
        text={sideGuidanceText}
        onTextChange={setSideGuidanceText}
        history={sideGuidanceHistory}
        isSubmitting={isSubmittingGuidance}
        onSubmit={handleSendGuidance}
      />

      <Dialog open={showCaseFindingWorkbench} onOpenChange={setShowCaseFindingWorkbench}>
        <DialogContent className="dialog-page-like max-w-none w-auto h-auto p-0 overflow-hidden flex flex-col">
          <DialogHeader className="sr-only">
            <DialogTitle>
              <Workflow className="h-4 w-4 text-cyan-600" />
              观天数雨
            </DialogTitle>
            <DialogDescription>
              观天数雨工作台，用于海关监测预警任务配置、任务生成、排队执行与报告查看。
            </DialogDescription>
          </DialogHeader>
          <div className="min-h-0 flex-1 overflow-hidden">
            <CaseFindingSettingsPanel
              currentUser={currentUser}
              sessionId={sessionId}
              reloadToken={caseFindingConfigReloadToken}
              homeAnalysisBusy={isTyping || isAnalyzing}
              manualAnalyzeModelConfigs={{
                analysis: modelProviderConfig,
                vector: vectorModelProviderConfig,
                parsing: parsingModelProviderConfig,
              }}
              selectedDatabaseSources={selectedDatabaseSources}
              selectedDatabaseSourceIds={effectiveSelectedDbSourceIds}
              dataSourceSelectionState={dataSourceSelection}
              analysisPrinciples={casePushAnalysisPrinciples}
              onApplyManualCaseAnalysis={handleApplyManualCaseAnalysis}
              onRequireDatabaseSourceSelection={handleRequireCaseFindingDatabaseSourceSelection}
              onApplyActionDataSourceSelection={applyCaseFindingActionDataSourceSelection}
              onOpenTaskInHome={handleOpenCaseFindingTaskInHome}
            />
          </div>
        </DialogContent>
      </Dialog>

      <SystemSettingsDialog
        open={showSystemSettings}
        onOpenChange={setShowSystemSettings}
        startupMode={startupMode}
        systemSettingsTab={systemSettingsTab}
        setSystemSettingsTab={setSystemSettingsTab}
        modelRoleStates={{
          analysis: {
            config: modelProviderConfig,
            showRawModelHeaders,
            modelHeadersInput,
            availableModels,
            isFetchingModelList,
            isTestingModelConnection,
            modelTestStatus,
            savedModels: orderModelProviders(modelProviderLibrary),
            selectedId: modelProviderConfig.id,
          },
          vector: {
            config: vectorModelProviderConfig,
            showRawModelHeaders: showRawVectorModelHeaders,
            modelHeadersInput: vectorModelHeadersInput,
            availableModels: vectorAvailableModels,
            isFetchingModelList: isFetchingVectorModelList,
            isTestingModelConnection: isTestingVectorModelConnection,
            modelTestStatus: vectorModelTestStatus,
            savedModels: orderModelProviders(vectorModelProviderLibrary),
            selectedId: vectorModelProviderConfig.id,
          },
          parsing: {
            config: parsingModelProviderConfig,
            showRawModelHeaders: showRawParsingModelHeaders,
            modelHeadersInput: parsingModelHeadersInput,
            availableModels: parsingAvailableModels,
            isFetchingModelList: isFetchingParsingModelList,
            isTestingModelConnection: isTestingParsingModelConnection,
            modelTestStatus: parsingModelTestStatus,
            savedModels: orderModelProviders(parsingModelProviderLibrary),
            selectedId: parsingModelProviderConfig.id,
          },
        }}
        setModelProviderConfigByRole={setModelProviderConfigByRole}
        applyModelPresetForRole={applyModelPresetForRole}
        setShowRawModelHeadersByRole={setShowRawModelHeadersByRole}
        setModelHeadersInputByRole={setModelHeadersInputByRole}
        handleFetchModelListForRole={handleFetchModelListForRole}
        handleTestModelConnectionForRole={handleTestModelConnectionForRole}
        handleSaveModelConfigForRole={handleSaveModelConfigForRole}
        handleSaveModelAsForRole={handleSaveModelAsForRole}
        handleSaveModelEditForRole={handleSaveModelEditForRole}
        handleToggleModelEnabledForRole={handleToggleModelEnabledForRole}
        handleApplySavedModelForRole={handleApplySavedModelForRole}
        handleDeleteSavedModelForRole={handleDeleteSavedModelForRole}
        handleTestSavedModelForRole={handleTestSavedModelForRole}
        dbType={dbType}
        handleDbTypeChange={handleDbTypeChange}
        dbConfig={dbConfig}
        setDbConfig={setDbConfig}
        getDefaultPort={getDefaultPortForDbType}
        availableDatabaseNames={availableDatabaseNames}
        isLoadingDatabaseNames={isLoadingDatabaseNames}
        databaseListError={databaseListError}
        maxComputeTables={maxComputeTables}
        maxComputeTableTotal={maxComputeTableTotal}
        maxComputeTableMatched={maxComputeTableMatched}
        maxComputeTableOffset={maxComputeTableOffset}
        isLoadingMaxComputeTables={isLoadingMaxComputeTables}
        maxComputeTableError={maxComputeTableError}
        handleFetchMaxComputeTables={handleFetchMaxComputeTables}
        dbContextSummary={dbContextSummary}
        dbKnowledgeSummary={dbKnowledgeSummary}
        dbKnowledgeUpdatedAt={dbKnowledgeUpdatedAt}
        isLoadingDbContext={isLoadingDbContext}
        handleLoadDbContext={handleLoadDbContext}
        handleFetchDatabaseNames={handleFetchDatabaseNames}
        handleTestConnection={handleTestConnection}
        isTestingDb={isTestingDb}
        isDbTested={isDbReady}
        dbPrompt={dbPrompt}
        setDbPrompt={setDbPrompt}
        handleGenerateSql={handleGenerateSql}
        isGeneratingSql={isGeneratingSql}
        dbGeneratedSql={dbGeneratedSql}
        setDbGeneratedSql={setDbGeneratedSql}
        dbDatasetName={dbDatasetName}
        setDbDatasetName={setDbDatasetName}
        dbExportFormat={dbExportFormat}
        setDbExportFormat={setDbExportFormat}
        dbExecuteMode={dbExecuteMode}
        setDbExecuteMode={setDbExecuteMode}
        dbPreviewColumns={dbPreviewColumns}
        dbPreviewRows={dbPreviewRows}
        dbPreviewRowCount={dbPreviewRowCount}
        dbPreviewTruncated={dbPreviewTruncated}
        dbPreviewMaxRows={dbPreviewMaxRows}
        handlePreviewSql={previewSql}
        isPreviewingDbSql={isPreviewingDbSql}
        handleExecuteDbSql={handleExecuteDbSql}
        isExecutingDbSql={isExecutingDbSql}
        handleSaveDatabaseConfig={handleSaveDatabaseConfig}
        savedDbConnections={savedDbConnections}
        selectedDbSourceIds={selectedDbSourceIds}
        handleToggleSavedDbSourceSelection={handleToggleSavedDbSourceSelection}
        handleApplySavedDbConnection={handleApplySavedDbConnection}
        handleDeleteSavedDbConnection={handleDeleteSavedDbConnection}
        deletingDbConnectionId={deletingDbConnectionId}
        analysisHistorySettings={analysisHistorySettings}
        setAnalysisHistorySettings={setAnalysisHistorySettings}
        analysisHistoryRuns={analysisHistoryRuns}
        analysisHistoryStats={analysisHistoryStats}
        selectedAnalysisHistoryRun={selectedAnalysisHistoryRun}
        analysisHistoryEvents={analysisHistoryEvents}
        isLoadingAnalysisHistory={isLoadingAnalysisHistory}
        isLoadingAnalysisHistoryDetail={isLoadingAnalysisHistoryDetail}
        isSavingAnalysisHistorySettings={isSavingAnalysisHistorySettings}
        isDeletingAnalysisHistory={isDeletingAnalysisHistory}
        handleRefreshAnalysisHistory={() => void loadAnalysisHistory()}
        handleSelectAnalysisHistoryRun={handleSelectAnalysisHistoryRun}
        handleSaveAnalysisHistorySettings={handleSaveAnalysisHistorySettings}
        handleDeleteAnalysisHistorySessions={handleDeleteAnalysisHistorySessions}
        configSnapshots={configSnapshots}
        isLoadingConfigSnapshots={isLoadingConfigSnapshots}
        isSavingConfigSnapshot={isSavingConfigSnapshot}
        loadingConfigSnapshotId={loadingConfigSnapshotId}
        deletingConfigSnapshotId={deletingConfigSnapshotId}
        handleRefreshConfigSnapshots={() => void loadConfigSnapshots()}
        handleSaveConfigSnapshot={handleSaveConfigSnapshot}
        handleLoadConfigSnapshot={handleLoadConfigSnapshot}
        handleDeleteConfigSnapshot={handleDeleteConfigSnapshot}
        dataDictionaryEntries={dataDictionaryEntries}
        dataDictionaryTotal={dataDictionaryTotal}
        isLoadingDataDictionary={isLoadingDataDictionary}
        isDeletingDataDictionary={isDeletingDataDictionary}
        isImportingDataDictionary={isImportingDataDictionary}
        handleRefreshDataDictionary={() => void loadDataDictionary()}
        handleDeleteDataDictionaryEntries={handleDeleteDataDictionaryEntries}
        handleSaveDataDictionaryEntry={handleSaveDataDictionaryEntry}
        handleImportDataDictionaryFile={handleImportDataDictionaryFile}
        isLoadingKnowledgeConfig={isLoadingKnowledgeConfig}
        loadKnowledgeConfig={loadKnowledgeConfig}
        knowledgeBaseEnabled={knowledgeBaseEnabled}
        setKnowledgeBaseEnabled={setKnowledgeBaseEnabled}
        yutuRecords={yutuRecords}
        currentUser={currentUser}
        isRecordingKnowledge={isRecordingKnowledge}
        knowledgePreferredView={knowledgePreferredView}
        setKnowledgePreferredView={setKnowledgePreferredView}
        showKnowledgeHints={showKnowledgeHints}
        setShowKnowledgeHints={setShowKnowledgeHints}
        autoOpenYutuAfterAnalysis={autoOpenYutuAfterAnalysis}
        setAutoOpenYutuAfterAnalysis={setAutoOpenYutuAfterAnalysis}
        externalKnowledgeEnabled={externalKnowledgeEnabled}
        setExternalKnowledgeEnabled={setExternalKnowledgeEnabled}
        onyxConfig={onyxConfig}
        setOnyxConfig={setOnyxConfig}
        difyConfig={difyConfig}
        setDifyConfig={setDifyConfig}
        knowledgeConnectors={knowledgeConnectors}
        setKnowledgeConnectors={setKnowledgeConnectors}
        knowledgeConnectorDiscovery={knowledgeConnectorDiscovery}
        knowledgeTestResults={knowledgeTestResults}
        handleTestKnowledgeProvider={handleTestKnowledgeProvider}
        knowledgeTestTarget={knowledgeTestTarget}
        isSavingKnowledgeConfig={isSavingKnowledgeConfig}
        handleSaveKnowledgeConfig={handleSaveKnowledgeConfig}
        knowledgeSettingsLoaded={knowledgeSettingsLoaded}
        marketplaceCatalog={marketplaceCatalog}
        isLoadingMarketplace={isLoadingMarketplace}
        isMarketplaceActionPending={isMarketplaceActionPending}
        handleRefreshMarketplace={() => void loadMarketplaceCatalog()}
        handleInstallMarketplaceItem={handleInstallMarketplaceItem}
        handleUpdateMarketplaceItemStatus={handleUpdateMarketplaceItemStatus}
        handleUninstallMarketplaceItem={handleUninstallMarketplaceItem}
        handleRegisterMarketplaceSkill={handleRegisterMarketplaceSkill}
      />

      <DatabaseRelationshipDialog
        open={showDatabaseRelationshipDialog}
        onOpenChange={setShowDatabaseRelationshipDialog}
        graph={dbSchemaGraph}
        loading={isLoadingSchemaGraph}
        onRefresh={handleLoadSchemaGraph}
      />

      {/* 数据库连接对话框 */}
      <DatabaseDialog
        open={showDatabaseDialog}
        onOpenChange={setShowDatabaseDialog}
        dbType={dbType}
        onDbTypeChange={handleDbTypeChange}
        dbConfig={dbConfig}
        setDbConfig={setDbConfig}
        getDefaultPort={getDefaultPortForDbType}
        availableDatabaseNames={availableDatabaseNames}
        isLoadingDatabaseNames={isLoadingDatabaseNames}
        databaseListError={databaseListError}
        dbContextSummary={dbContextSummary}
        isLoadingDbContext={isLoadingDbContext}
        onLoadDbContext={handleLoadDbContext}
        onFetchDatabaseNames={handleFetchDatabaseNames}
        onTestConnection={handleTestConnection}
        isTestingDb={isTestingDb}
        isDbTested={isDbReady}
        dbPrompt={dbPrompt}
        setDbPrompt={setDbPrompt}
        onGenerateSql={handleGenerateSql}
        isGeneratingSql={isGeneratingSql}
        dbGeneratedSql={dbGeneratedSql}
        setDbGeneratedSql={setDbGeneratedSql}
        dbDatasetName={dbDatasetName}
        setDbDatasetName={setDbDatasetName}
        dbExportFormat={dbExportFormat}
        setDbExportFormat={setDbExportFormat}
        dbExecuteMode={dbExecuteMode}
        setDbExecuteMode={setDbExecuteMode}
        dbPreviewColumns={dbPreviewColumns}
        dbPreviewRows={dbPreviewRows}
        dbPreviewRowCount={dbPreviewRowCount}
        dbPreviewTruncated={dbPreviewTruncated}
        dbPreviewMaxRows={dbPreviewMaxRows}
        onPreviewSql={previewSql}
        isPreviewingDbSql={isPreviewingDbSql}
        onExecuteSql={handleExecuteDbSql}
        isExecutingDbSql={isExecutingDbSql}
      />

      {/* 容器/宿主机网络问题：生成 docker 修复命令并弹窗供一键复制 */}
      <DockerFixHost />
    </>
  );
}
