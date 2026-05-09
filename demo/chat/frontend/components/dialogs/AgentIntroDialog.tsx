"use client";

import Image from "next/image";
import { useEffect, useMemo, useRef, useState } from "react";

import { cn } from "@/lib/utils";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  AlertTriangle,
  BadgeCheck,
  Bot,
  BrainCircuit,
  Database,
  FileText,
  Files,
  FolderTree,
  Gauge,
  Globe2,
  Layers3,
  NotebookText,
  Rocket,
  ScrollText,
  ServerCog,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";

interface AgentIntroDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

type SectionIcon = typeof Bot;

type IntroSection = {
  id: string;
  page: string;
  eyebrow: string;
  title: string;
  summary: string;
  icon: SectionIcon;
};

type IntroSectionGroup = {
  title: string;
  caption: string;
  items: string[];
};

const introSections: IntroSection[] = [
  {
    id: "overview",
    page: "01",
    eyebrow: "项目总览",
    title: "DeepAnalyze 产品说明书",
    summary: "一套围绕数据接入、自治分析、报告输出与知识沉淀构建的智能分析工作台。",
    icon: Sparkles,
  },
  {
    id: "workflow",
    page: "02",
    eyebrow: "工作流",
    title: "一张图看懂完整分析闭环",
    summary: "从模型准备、数据接入到结果输出与沉淀，所有关键动作都能在同一工作台内完成。",
    icon: Workflow,
  },
  {
    id: "features",
    page: "03",
    eyebrow: "功能版图",
    title: "覆盖全链路的数据科学能力",
    summary: "不是单一问答界面，而是把模型、数据库、知识库、项目快照与导出统一编排成一个产品。",
    icon: Layers3,
  },
  {
    id: "surfaces",
    page: "04",
    eyebrow: "工作台结构",
    title: "核心界面与系统设置入口",
    summary: "三栏主界面负责执行与观察，系统设置负责管理模型、数据库、知识库、字典、工具和历史。",
    icon: FolderTree,
  },
  {
    id: "advantages",
    page: "05",
    eyebrow: "项目优势",
    title: "为什么它不是普通聊天机器人",
    summary: "DeepAnalyze 的价值在于自治分析能力、开源可控、数据治理意识和本地可部署性。",
    icon: BrainCircuit,
  },
  {
    id: "usage",
    page: "06",
    eyebrow: "使用方法",
    title: "推荐上手路径与常见操作",
    summary: "先配模型，再接数据，然后发起分析、复核轨迹、保存项目并导出结论，是效率最高的使用路径。",
    icon: Rocket,
  },
  {
    id: "operations",
    page: "07",
    eyebrow: "部署运维",
    title: "本地与 ECS 的落地方式",
    summary: "支持本地开发、远程模型接入和 ECS 部署，当前公网入口为 rainforgrain.top:8420。",
    icon: ServerCog,
  },
  {
    id: "cautions",
    page: "08",
    eyebrow: "使用须知",
    title: "需要注意的边界、风险与排障点",
    summary: "模型配置、数据库只读策略、长时间 pending、导出链路和公网入口是最容易踩坑的几个地方。",
    icon: ShieldCheck,
  },
];

const introSectionMap = new Map(introSections.map((section) => [section.id, section]));

const introSectionGroups: IntroSectionGroup[] = [
  {
    title: "项目总览",
    caption: "先建立整体认识",
    items: ["overview", "workflow"],
  },
  {
    title: "能力结构",
    caption: "理解产品覆盖面与工作台入口",
    items: ["features", "surfaces", "advantages"],
  },
  {
    title: "使用与运维",
    caption: "关注上手路径、部署方式与注意事项",
    items: ["usage", "operations", "cautions"],
  },
];

const heroMetrics = [
  { label: "模型预设", value: "13+", note: "内置与兼容 OpenAI 风格接口" },
  { label: "分析轮次", value: "30", note: "自治推理与执行上限" },
  { label: "核心设置面板", value: "6", note: "模型、数据库、知识、工具、字典、历史" },
  { label: "部署形态", value: "3", note: "本地开发、远程 API、ECS 公网入口" },
];

const workflowSteps = [
  {
    step: "01",
    title: "模型就位",
    text: "从本地 vLLM、远程 OpenAI 风格接口或云端服务中选定一个可用模型，并完成连通测试。",
  },
  {
    step: "02",
    title: "数据接入",
    text: "上传文件、连接数据库、载入知识库或恢复项目快照，让分析上下文一次成型。",
  },
  {
    step: "03",
    title: "自治分析",
    text: "智能体自动拆解任务，在 Python、R、SQL、表格和报告流程之间切换，逐步收敛结论。",
  },
  {
    step: "04",
    title: "结果输出",
    text: "在对话区、运行侧栏、数据脉络、导出报告和工作区文件中同时沉淀分析产物。",
  },
  {
    step: "05",
    title: "知识沉淀",
    text: "把错误经验、项目快照、数据字典和分析历史保留下来，形成可复用的组织记忆。",
  },
];

const capabilityGroups = [
  {
    title: "模型与智能体",
    icon: Bot,
    items: [
      "多模型预设与自定义 OpenAI-Compatible 接口",
      "三种分析深度：聚焦诉求、适度扩展、广泛延展",
      "多轮自治推理、任务分解与执行状态跟踪",
    ],
  },
  {
    title: "数据接入与理解",
    icon: Database,
    items: [
      "数据库连接、关系图谱、SQL 读取与结构理解",
      "CSV、Excel、JSON、Parquet、文本等文件上传与工作区管理",
      "数据字典、字段说明、业务口径与元数据补充",
    ],
  },
  {
    title: "执行与产出",
    icon: FileText,
    items: [
      "Python / R / SQL 执行与结果回传",
      "图表、表格、Markdown 报告、PDF / DOCX 导出",
      "项目保存、恢复、复盘与会话持久化",
    ],
  },
  {
    title: "经验与扩展",
    icon: NotebookText,
    items: [
      "Yutu 斩棘知识库记录错误与解决方案",
      "工具与技能市场支持安装与集成状态管理",
      "本地部署、远程 API、ECS 公网入口三套运行方式",
    ],
  },
];

const workspaceSurfaces = [
  {
    title: "左侧管理带",
    text: "文件树、项目快照、知识入口与结构化数据源都从这里进入，负责‘把材料备齐’。",
  },
  {
    title: "中部分析画布",
    text: "对话、代码输出、表格结果与导出预览在同一条分析主线中展开，是主要工作区。",
  },
  {
    title: "右侧指导与运行态",
    text: "过程指导、执行上下文、运行侧栏和数据线索帮助你理解智能体正在做什么。",
  },
];

const settingsSurfaces = [
  "模型设置：选择提供商、拉取模型列表、连通测试、保存配置。",
  "数据库设置：管理连接、读取表结构、生成关系脉络。",
  "知识库设置：维护知识条目与错误解决方案。",
  "工具与技能：查看市场目录、安装状态与可用能力。",
  "数据字典：补充字段解释、口径和语义约束。",
  "分析历史：回看最近会话、关键事件和运行轨迹。",
];

const advantages = [
  {
    title: "开源可控",
    text: "模型、代码、数据与部署流程都能掌控在自己手里，适合私有数据、内网与合规场景。",
  },
  {
    title: "不是只会回答，而是会执行",
    text: "它会组织 SQL、脚本、报告和文件工作流，而不是停留在聊天层面。",
  },
  {
    title: "多模型敏捷切换",
    text: "模型接口和预设是可替换的，便于按成本、速度或能力切换底层模型。",
  },
  {
    title: "更像真正的数据分析台",
    text: "数据库脉络、数据字典、项目保存、知识沉淀和导出链路已经被做成产品能力。",
  },
  {
    title: "中式正式报告友好",
    text: "针对中文分析、结构化结论与正式报告输出进行了长期打磨，更贴近实际工作产出。",
  },
  {
    title: "部署路径完整",
    text: "从本地试用到 ECS 公网部署，脚本、运维和故障恢复路径都已经打通。",
  },
];

const usageSteps = [
  {
    title: "先配模型，再开始任何分析",
    detail: "如果没有一个真正可用的模型端点，后续上传数据和提问都会停留在界面层，无法形成有效结果。",
  },
  {
    title: "优先把上下文一次准备完整",
    detail: "上传文件、连接数据库、加载知识或打开项目快照后再发起问题，智能体会更快进入高质量分析。",
  },
  {
    title: "把运行侧栏和分析历史当作审计线索",
    detail: "复杂问题不要只看最终回答，建议同步查看运行态、历史事件和工作区文件，便于确认推理依据。",
  },
  {
    title: "重要结果及时保存项目并导出",
    detail: "项目快照适合长链路分析留档，导出报告适合对外流转，二者搭配能避免重跑。",
  },
];

const operationsCards = [
  {
    title: "本地开发",
    text: "适合调界面、联调模型配置与验证数据流。默认本地前端入口是 4000。",
    code: "bash start.sh\n# 需要时停止\nbash stop.sh",
  },
  {
    title: "ECS 正式入口",
    text: "公网推荐直接走部署与 HTTPS 一体化脚本，目标是让 8420 同时承载前端与后端路由。",
    code: "bash scripts/deploy_ecs_with_https.sh\nbash scripts/ecs_service.sh health",
  },
  {
    title: "成功验收",
    text: "只有本机前后端和公网根路径、健康接口都正常，才算真正部署完成。",
    code: "curl -kI https://rainforgrain.top:8420/\ncurl -k https://rainforgrain.top:8420/health",
  },
];

const cautions = [
  {
    title: "模型必须先通",
    detail: "无论是本地 vLLM、远程 OpenAI 兼容接口还是云服务，先做连通测试再保存。",
  },
  {
    title: "数据库查询默认只读",
    detail: "当前工作流明确偏向分析安全，先读、先看、先验证，不以写入数据库为目标。",
  },
  {
    title: "release pending 不等于失败",
    detail: "ECS 部署时如果 npm install 仍在运行、node_modules 仍在增长，应继续等待，而不是立刻中断。",
  },
  {
    title: "/health 正常但 / 404 时优先查 nginx",
    detail: "这通常不是前端构建失败，而是 8420 根路径还在错误代理到 API。先重跑 HTTPS 修复脚本。",
  },
  {
    title: "部分技能或工具可能只是部分接通",
    detail: "市场里存在 ready、partial、not ready 三种状态，不应对每个条目都假设可立即执行。",
  },
  {
    title: "项目快照与导出都会放大工作区体量",
    detail: "大体量分析应主动管理工作区和快照数量，避免历史沉淀过大影响后续使用。",
  },
];

function SectionPage({
  section,
  totalPages,
  children,
  assignRef,
}: {
  section: IntroSection;
  totalPages: number;
  children: React.ReactNode;
  assignRef: (id: string) => (node: HTMLDivElement | null) => void;
}) {
  const Icon = section.icon;

  return (
    <section className="scroll-mt-6" data-section={section.id} ref={assignRef(section.id)}>
      <article className="mx-auto max-w-[980px] overflow-hidden rounded-[28px] border border-slate-200/80 bg-white shadow-[0_35px_120px_-55px_rgba(15,23,42,0.42)]">
        <div
          className="border-b border-slate-200/80 px-7 py-6"
          style={{
            background:
              "radial-gradient(circle at top right, rgba(14,165,233,0.18), transparent 34%), linear-gradient(180deg, rgba(248,250,252,0.98) 0%, rgba(241,245,249,0.94) 100%)",
          }}
        >
          <div className="flex flex-col gap-5 md:flex-row md:items-start md:justify-between">
            <div className="max-w-3xl">
              <div className="inline-flex items-center gap-2 rounded-full border border-cyan-200 bg-white/80 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.26em] text-cyan-900">
                <Icon className="h-3.5 w-3.5" />
                {section.eyebrow}
              </div>
              <h2
                className="mt-4 text-3xl leading-tight font-semibold text-slate-950 md:text-[2.2rem]"
                style={{ fontFamily: '"Iowan Old Style", "Palatino Linotype", Georgia, serif' }}
              >
                {section.title}
              </h2>
              <p className="mt-3 max-w-2xl text-sm leading-7 text-slate-600 md:text-[15px]">{section.summary}</p>
            </div>
            <div className="flex shrink-0 items-start justify-end">
              <div className="rounded-[22px] border border-slate-200 bg-white/85 px-4 py-3 text-right shadow-sm backdrop-blur">
                <div className="text-[10px] uppercase tracking-[0.32em] text-slate-400">Page</div>
                <div className="mt-1 text-3xl font-semibold text-slate-950">{section.page}</div>
              </div>
            </div>
          </div>
        </div>
        <div className="px-7 py-7">{children}</div>
        <div className="flex items-center justify-between border-t border-slate-200/80 bg-slate-50 px-7 py-4 text-xs text-slate-500">
          <span>DeepAnalyze Product Atlas</span>
          <span>
            {section.page} / {String(totalPages).padStart(2, "0")}
          </span>
        </div>
      </article>
    </section>
  );
}

function CodePanel({ title, code, text }: { title: string; code: string; text: string }) {
  return (
    <div className="rounded-[24px] border border-slate-200 bg-slate-950 p-5 text-slate-50 shadow-[0_25px_80px_-50px_rgba(2,6,23,0.85)]">
      <div className="text-sm font-semibold">{title}</div>
      <p className="mt-2 text-sm leading-6 text-slate-300">{text}</p>
      <pre className="mt-4 overflow-x-auto rounded-2xl bg-black/35 px-4 py-4 text-[13px] leading-6 text-cyan-100">
        <code>{code}</code>
      </pre>
    </div>
  );
}

export function AgentIntroDialog({ open, onOpenChange }: AgentIntroDialogProps) {
  const [activeSection, setActiveSection] = useState(introSections[0].id);
  const scrollAreaRef = useRef<HTMLDivElement | null>(null);
  const sectionRefs = useRef<Record<string, HTMLDivElement | null>>({});

  const currentSection = useMemo(
    () => introSections.find((section) => section.id === activeSection) ?? introSections[0],
    [activeSection],
  );

  useEffect(() => {
    if (!open || !scrollAreaRef.current) {
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        const visibleEntry = entries
          .filter((entry) => entry.isIntersecting)
          .sort((left, right) => right.intersectionRatio - left.intersectionRatio)[0];

        if (!visibleEntry) {
          return;
        }

        const sectionId = visibleEntry.target.getAttribute("data-section");
        if (sectionId) {
          setActiveSection(sectionId);
        }
      },
      {
        root: scrollAreaRef.current,
        threshold: [0.2, 0.35, 0.55, 0.75],
        rootMargin: "-6% 0px -48% 0px",
      },
    );

    Object.values(sectionRefs.current).forEach((node) => {
      if (node) {
        observer.observe(node);
      }
    });

    return () => observer.disconnect();
  }, [open]);

  const assignSectionRef = (id: string) => (node: HTMLDivElement | null) => {
    sectionRefs.current[id] = node;
  };

  const jumpToSection = (id: string) => {
    sectionRefs.current[id]?.scrollIntoView({ behavior: "smooth", block: "start" });
    setActiveSection(id);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="dialog-page-like max-w-none min-h-0 p-0 overflow-hidden flex flex-col"
        style={{ width: "96vw", height: "94vh" }}
      >
        <DialogHeader className="border-b border-slate-200/80 bg-white/90 px-6 py-4 backdrop-blur">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <DialogTitle className="flex items-center gap-3 text-slate-950">
                <div className="rounded-2xl border border-cyan-200 bg-cyan-50 p-2 text-cyan-700">
                  <Bot className="h-5 w-5" />
                </div>
                智能体介绍
              </DialogTitle>
              <DialogDescription className="mt-2 text-sm leading-6 text-slate-600">
                这是一份面向当前 DeepAnalyze 产品的项目说明书，集中展示功能、优势、使用路径、部署方式与注意事项。
              </DialogDescription>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
              <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5">Edition v1.1.27</span>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5">Public: rainforgrain.top:8420</span>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5">Current page: {currentSection.page}</span>
            </div>
          </div>
        </DialogHeader>

        <div className="grid flex-1 min-h-0 bg-slate-100 sm:grid-cols-[320px_minmax(0,1fr)]">
          <aside className="hidden min-h-0 flex-col border-r border-slate-200/80 bg-slate-950 text-slate-100 sm:flex">
            <div className="border-b border-white/10 px-5 py-5">
              <div className="flex items-center gap-3">
                <div className="rounded-[22px] border border-cyan-400/30 bg-cyan-400/10 p-2.5">
                  <Sparkles className="h-5 w-5 text-cyan-200" />
                </div>
                <div>
                  <div className="text-[11px] uppercase tracking-[0.34em] text-cyan-200/70">Project Atlas</div>
                  <div className="mt-1 text-lg font-semibold">目录</div>
                </div>
              </div>
              <p className="mt-4 text-sm leading-6 text-slate-300">
                把当前版本的能力、工作流、部署和边界条件整合为一份可快速检索的说明书。
              </p>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto px-4 py-5">
              <nav className="space-y-4">
                {introSectionGroups.map((group) => (
                  <div key={group.title} className="rounded-[24px] border border-white/8 bg-white/[0.03] p-3">
                    <div className="px-2">
                      <div className="text-[11px] uppercase tracking-[0.28em] text-cyan-200/70">{group.title}</div>
                      <div className="mt-1 text-xs leading-5 text-slate-400">{group.caption}</div>
                    </div>
                    <div className="mt-3 space-y-2 border-l border-white/8 pl-3">
                      {group.items.map((sectionId) => {
                        const section = introSectionMap.get(sectionId);
                        if (!section) {
                          return null;
                        }

                        const Icon = section.icon;
                        return (
                          <button
                            key={section.id}
                            type="button"
                            onClick={() => jumpToSection(section.id)}
                            className={cn(
                              "group w-full rounded-[20px] border px-3 py-3 text-left transition-all",
                              activeSection === section.id
                                ? "border-cyan-300/40 bg-white/12 shadow-[0_12px_30px_-18px_rgba(103,232,249,0.55)]"
                                : "border-white/8 bg-white/[0.04] hover:border-white/15 hover:bg-white/[0.08]",
                            )}
                          >
                            <div className="flex items-start gap-3">
                              <div
                                className={cn(
                                  "mt-0.5 rounded-2xl p-2",
                                  activeSection === section.id ? "bg-cyan-300/15 text-cyan-100" : "bg-white/8 text-slate-300",
                                )}
                              >
                                <Icon className="h-4 w-4" />
                              </div>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center justify-between gap-3">
                                  <div className="truncate text-sm font-medium text-white">{section.title}</div>
                                  <div className="shrink-0 text-[11px] font-medium tracking-[0.24em] text-slate-400">{section.page}</div>
                                </div>
                                <div className="mt-1 line-clamp-2 text-xs leading-5 text-slate-300/85">{section.summary}</div>
                              </div>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </nav>

              <div className="rounded-[24px] border border-cyan-400/20 bg-gradient-to-br from-cyan-400/12 via-transparent to-cyan-300/6 p-4">
                <div className="text-[11px] uppercase tracking-[0.32em] text-cyan-200/70">推荐阅读顺序</div>
                <div className="mt-3 space-y-2 text-sm leading-6 text-slate-200">
                  <div>1. 总览与工作流</div>
                  <div>2. 功能版图与核心工作台</div>
                  <div>3. 优势、使用路径、部署与风险边界</div>
                </div>
              </div>
            </div>
          </aside>

          <div
            ref={scrollAreaRef}
            className="min-h-0 overflow-y-auto px-4 py-4 sm:px-6 sm:py-6"
            style={{
              background:
                "radial-gradient(circle at top, rgba(14,165,233,0.08), transparent 34%), linear-gradient(180deg, #eff6ff 0%, #f8fafc 42%, #f1f5f9 100%)",
            }}
          >
            <div className="mx-auto mb-4 flex max-w-[980px] gap-2 overflow-x-auto pb-1 sm:hidden">
              {introSections.map((section) => (
                <button
                  key={section.id}
                  type="button"
                  onClick={() => jumpToSection(section.id)}
                  className={cn(
                    "shrink-0 rounded-full border px-3 py-2 text-xs font-medium transition-colors",
                    activeSection === section.id
                      ? "border-cyan-300 bg-cyan-50 text-cyan-900"
                      : "border-slate-200 bg-white text-slate-600",
                  )}
                >
                  {section.page} · {section.title}
                </button>
              ))}
            </div>

            <div className="space-y-6">
              <SectionPage section={introSections[0]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-6 lg:grid-cols-[1.2fr_0.8fr]">
                  <div className="rounded-[28px] border border-slate-200 bg-gradient-to-br from-slate-950 via-slate-900 to-cyan-950 p-6 text-white shadow-[0_30px_120px_-60px_rgba(8,47,73,0.95)]">
                    <div className="flex items-center gap-3">
                      <div className="rounded-[24px] border border-white/15 bg-white/10 p-3 backdrop-blur">
                        <Image src="/logo.png" alt="DeepAnalyze" width={56} height={56} className="h-14 w-14 object-contain" />
                      </div>
                      <div>
                        <div className="text-[11px] uppercase tracking-[0.34em] text-cyan-200/70">DeepAnalyze</div>
                        <div
                          className="mt-1 text-[2rem] font-semibold leading-none"
                          style={{ fontFamily: '"Iowan Old Style", "Palatino Linotype", Georgia, serif' }}
                        >
                          自治数据科学工作台
                        </div>
                      </div>
                    </div>
                    <p className="mt-6 max-w-2xl text-[15px] leading-8 text-slate-200">
                      它不是一个只会回复文本的聊天机器人，而是一套面向真实数据场景的分析系统：能接模型、吃数据、跑 SQL / Python / R、组织报告、保存项目、沉淀经验，还能真正部署到本地或公网环境中使用。
                    </p>
                    <div className="mt-6 flex flex-wrap gap-2 text-xs">
                      {[
                        "开放模型接入",
                        "数据库脉络",
                        "项目快照",
                        "知识沉淀",
                        "报告导出",
                        "ECS 公网部署",
                      ].map((tag) => (
                        <span key={tag} className="rounded-full border border-white/12 bg-white/8 px-3 py-1.5 text-slate-100">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
                    {heroMetrics.map((metric) => (
                      <div key={metric.label} className="rounded-[24px] border border-slate-200 bg-white p-5 shadow-sm">
                        <div className="text-[11px] uppercase tracking-[0.28em] text-slate-400">{metric.label}</div>
                        <div className="mt-3 text-3xl font-semibold text-slate-950">{metric.value}</div>
                        <p className="mt-2 text-sm leading-6 text-slate-600">{metric.note}</p>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="mt-6 grid gap-4 lg:grid-cols-3">
                  <div className="rounded-[24px] border border-slate-200 bg-slate-50 p-5">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <Globe2 className="h-4 w-4 text-cyan-700" />
                      适用对象
                    </div>
                    <p className="mt-3 text-sm leading-7 text-slate-600">需要把模型能力真正落到数据分析、风险识别、报告撰写和组织复盘中的团队与个人。</p>
                  </div>
                  <div className="rounded-[24px] border border-slate-200 bg-slate-50 p-5">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <Gauge className="h-4 w-4 text-cyan-700" />
                      最强场景
                    </div>
                    <p className="mt-3 text-sm leading-7 text-slate-600">结构化数据研究、数据库问题排查、业务风险分析、正式分析报告生成与多轮自治任务执行。</p>
                  </div>
                  <div className="rounded-[24px] border border-slate-200 bg-slate-50 p-5">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <BadgeCheck className="h-4 w-4 text-cyan-700" />
                      当前版本重点
                    </div>
                    <p className="mt-3 text-sm leading-7 text-slate-600">当前项目已经形成前端、后端、部署脚本与公网入口的完整闭环，适合持续迭代产品化能力。</p>
                  </div>
                </div>
              </SectionPage>

              <SectionPage section={introSections[1]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="space-y-6">
                  <div className="rounded-[28px] border border-slate-200 bg-slate-950 p-6 text-white">
                    <div className="text-sm font-semibold text-cyan-100">图示 A · 分析飞轮</div>
                    <div className="mt-5 grid gap-4 lg:grid-cols-5">
                      {workflowSteps.map((item) => (
                        <div key={item.step} className="relative rounded-[24px] border border-white/10 bg-white/6 p-4">
                          <div className="text-[10px] uppercase tracking-[0.28em] text-cyan-200/80">Step {item.step}</div>
                          <div className="mt-2 text-base font-semibold text-white">{item.title}</div>
                          <p className="mt-2 text-sm leading-6 text-slate-200">{item.text}</p>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="grid gap-6 lg:grid-cols-[1.15fr_0.85fr]">
                    <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                      <div className="text-sm font-semibold text-slate-900">图示 B · 三栏工作台结构</div>
                      <div className="mt-5 grid gap-4 lg:grid-cols-[0.82fr_1.18fr_0.82fr]">
                        {workspaceSurfaces.map((surface, index) => (
                          <div key={surface.title} className="rounded-[24px] border border-slate-200 bg-slate-50 p-4">
                            <div className="text-[10px] uppercase tracking-[0.28em] text-slate-400">Panel {index + 1}</div>
                            <div className="mt-2 text-base font-semibold text-slate-900">{surface.title}</div>
                            <p className="mt-2 text-sm leading-6 text-slate-600">{surface.text}</p>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                      <div className="text-sm font-semibold text-slate-900">工作方式总结</div>
                      <ul className="mt-4 space-y-3 text-sm leading-7 text-slate-600">
                        <li>• 智能体不是单轮问答，而是不断执行、读取、判断、写回结果的循环。</li>
                        <li>• 数据、代码、结论和报告都在同一条上下文主线上汇聚。</li>
                        <li>• 每次输出不仅是答案，还伴随运行轨迹、文件副产物和项目级沉淀。</li>
                      </ul>
                    </div>
                  </div>
                </div>
              </SectionPage>

              <SectionPage section={introSections[2]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-5 lg:grid-cols-2">
                  {capabilityGroups.map((group) => {
                    const Icon = group.icon;

                    return (
                      <div key={group.title} className="rounded-[26px] border border-slate-200 bg-white p-6 shadow-sm">
                        <div className="flex items-center gap-3">
                          <div className="rounded-2xl border border-cyan-200 bg-cyan-50 p-2 text-cyan-700">
                            <Icon className="h-5 w-5" />
                          </div>
                          <div className="text-lg font-semibold text-slate-900">{group.title}</div>
                        </div>
                        <ul className="mt-5 space-y-3 text-sm leading-7 text-slate-600">
                          {group.items.map((item) => (
                            <li key={item} className="flex gap-3">
                              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-500" />
                              <span>{item}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    );
                  })}
                </div>
              </SectionPage>

              <SectionPage section={introSections[3]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-6 lg:grid-cols-[1.05fr_0.95fr]">
                  <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <FolderTree className="h-4 w-4 text-cyan-700" />
                      六大系统设置入口
                    </div>
                    <div className="mt-4 space-y-3 text-sm leading-7 text-slate-600">
                      {settingsSurfaces.map((item) => (
                        <div key={item} className="rounded-[20px] border border-slate-200 bg-slate-50 px-4 py-3">
                          {item}
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-6">
                    <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                      <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                        <Files className="h-4 w-4 text-cyan-700" />
                        结果会落在哪里
                      </div>
                      <div className="mt-4 grid gap-3 sm:grid-cols-2">
                        {[
                          "对话区：看到解释、结论与操作反馈。",
                          "运行侧栏：看到当前步骤、进度与执行上下文。",
                          "工作区：保存中间文件、图表、报表与输出。",
                          "项目快照：保存整轮分析的复盘入口。",
                        ].map((item) => (
                          <div key={item} className="rounded-[20px] border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-600">
                            {item}
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="rounded-[28px] border border-slate-200 bg-slate-950 p-6 text-white shadow-[0_30px_100px_-60px_rgba(2,6,23,0.95)]">
                      <div className="flex items-center gap-2 text-sm font-semibold text-cyan-100">
                        <Database className="h-4 w-4" />
                        典型组合路径
                      </div>
                      <p className="mt-3 text-sm leading-7 text-slate-300">
                        模型设置 → 数据库设置 → 数据脉络 → 智能分析 → 分析历史 / 项目保存，是最能体现这个产品完整度的一条主线。
                      </p>
                    </div>
                  </div>
                </div>
              </SectionPage>

              <SectionPage section={introSections[4]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-5 lg:grid-cols-2">
                  {advantages.map((item) => (
                    <div key={item.title} className="rounded-[26px] border border-slate-200 bg-white p-6 shadow-sm">
                      <div className="flex items-center gap-2 text-base font-semibold text-slate-900">
                        <BadgeCheck className="h-4 w-4 text-cyan-700" />
                        {item.title}
                      </div>
                      <p className="mt-3 text-sm leading-7 text-slate-600">{item.text}</p>
                    </div>
                  ))}
                </div>

                <div className="mt-6 rounded-[28px] border border-slate-200 bg-slate-50 p-6">
                  <div className="text-sm font-semibold text-slate-900">普通聊天工具 vs DeepAnalyze</div>
                  <div className="mt-4 grid gap-4 lg:grid-cols-2">
                    <div className="rounded-[22px] border border-slate-200 bg-white p-5">
                      <div className="text-sm font-semibold text-slate-900">普通聊天工具</div>
                      <ul className="mt-3 space-y-2 text-sm leading-6 text-slate-600">
                        <li>• 以回答文本为主，执行链条短。</li>
                        <li>• 很少管理数据库、项目快照和知识沉淀。</li>
                        <li>• 对部署、导出和组织复盘支持有限。</li>
                      </ul>
                    </div>
                    <div className="rounded-[22px] border border-cyan-200 bg-cyan-50/60 p-5">
                      <div className="text-sm font-semibold text-slate-900">DeepAnalyze</div>
                      <ul className="mt-3 space-y-2 text-sm leading-6 text-slate-700">
                        <li>• 能把模型、数据、执行、导出与项目沉淀编排成闭环。</li>
                        <li>• 有数据库脉络、数据字典、工具市场和错误知识库。</li>
                        <li>• 真正支持本地与 ECS 部署，适合长期运营的产品形态。</li>
                      </ul>
                    </div>
                  </div>
                </div>
              </SectionPage>

              <SectionPage section={introSections[5]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
                  <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                    <div className="text-sm font-semibold text-slate-900">推荐上手顺序</div>
                    <div className="mt-4 space-y-4">
                      {usageSteps.map((step, index) => (
                        <div key={step.title} className="rounded-[22px] border border-slate-200 bg-slate-50 p-4">
                          <div className="text-[10px] uppercase tracking-[0.28em] text-slate-400">Step {index + 1}</div>
                          <div className="mt-1 text-base font-semibold text-slate-900">{step.title}</div>
                          <p className="mt-2 text-sm leading-6 text-slate-600">{step.detail}</p>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-6">
                    <div className="rounded-[28px] border border-slate-200 bg-slate-950 p-6 text-white shadow-[0_30px_100px_-60px_rgba(2,6,23,0.95)]">
                      <div className="text-sm font-semibold text-cyan-100">图示 C · 一次高质量分析的标准路径</div>
                      <div className="mt-4 grid gap-3 text-sm leading-6 text-slate-200">
                        {[
                          "模型配置与连通测试通过",
                          "上传文件 / 打开数据库 / 恢复项目快照",
                          "用明确问题启动分析，观察运行轨迹",
                          "复核工作区文件、数据脉络与中间表格",
                          "保存项目并导出正式结果",
                        ].map((item) => (
                          <div key={item} className="flex items-start gap-3 rounded-[18px] border border-white/10 bg-white/6 px-4 py-3">
                            <span className="mt-1 h-1.5 w-1.5 rounded-full bg-cyan-300" />
                            <span>{item}</span>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                      <div className="text-sm font-semibold text-slate-900">适合拿来做什么</div>
                      <div className="mt-4 grid gap-3 sm:grid-cols-2">
                        {[
                          "数据库问题排查与结构摸底",
                          "业务风险排查与线索归因",
                          "跨文件、多表数据的综合分析",
                          "正式分析报告与复盘材料整理",
                        ].map((item) => (
                          <div key={item} className="rounded-[20px] border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-600">
                            {item}
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              </SectionPage>

              <SectionPage section={introSections[6]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-6 lg:grid-cols-3">
                  {operationsCards.map((card) => (
                    <CodePanel key={card.title} title={card.title} text={card.text} code={card.code} />
                  ))}
                </div>

                <div className="mt-6 grid gap-6 lg:grid-cols-[1.05fr_0.95fr]">
                  <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <ServerCog className="h-4 w-4 text-cyan-700" />
                      当前已验证的公网形态
                    </div>
                    <ul className="mt-4 space-y-3 text-sm leading-7 text-slate-600">
                      <li>• 入口域名：rainforgrain.top:8420</li>
                      <li>• 根路径 `/`：应返回前端登录页 HTML</li>
                      <li>• 健康接口 `/health`：应返回后端 JSON</li>
                      <li>• 部署命令：`bash scripts/deploy_ecs_with_https.sh`</li>
                    </ul>
                  </div>

                  <div className="rounded-[28px] border border-slate-200 bg-white p-6 shadow-sm">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                      <Globe2 className="h-4 w-4 text-cyan-700" />
                      运维时最重要的确认项
                    </div>
                    <ul className="mt-4 space-y-3 text-sm leading-7 text-slate-600">
                      <li>• detached release 状态文件必须写到 `success`。</li>
                      <li>• ECS 本机前后端都要健康，不能只看公网某一个接口。</li>
                      <li>• 如果 `/health` 正常而 `/` 仍是 404，应优先修 nginx 根路径代理。</li>
                    </ul>
                  </div>
                </div>
              </SectionPage>

              <SectionPage section={introSections[7]} totalPages={introSections.length} assignRef={assignSectionRef}>
                <div className="grid gap-5 lg:grid-cols-2">
                  {cautions.map((item) => (
                    <div key={item.title} className="rounded-[26px] border border-amber-200 bg-amber-50/80 p-6 shadow-sm">
                      <div className="flex items-center gap-2 text-base font-semibold text-amber-950">
                        <AlertTriangle className="h-4 w-4 text-amber-700" />
                        {item.title}
                      </div>
                      <p className="mt-3 text-sm leading-7 text-amber-950/80">{item.detail}</p>
                    </div>
                  ))}
                </div>

                <div className="mt-6 rounded-[28px] border border-slate-200 bg-slate-950 p-6 text-white shadow-[0_30px_100px_-60px_rgba(2,6,23,0.95)]">
                  <div className="flex items-center gap-2 text-sm font-semibold text-cyan-100">
                    <ScrollText className="h-4 w-4" />
                    最短成功清单
                  </div>
                  <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    {[
                      "模型已测试通过",
                      "数据源已接入或项目已恢复",
                      "运行侧栏中能看到执行轨迹",
                      "工作区中有中间结果或导出文件",
                      "项目已保存或报告已导出",
                      "部署时根路径和 /health 都已验收",
                    ].map((item) => (
                      <div key={item} className="flex items-center gap-3 rounded-[18px] border border-white/10 bg-white/6 px-4 py-3 text-sm text-slate-100">
                        <ShieldCheck className="h-4 w-4 shrink-0 text-cyan-300" />
                        <span>{item}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </SectionPage>
            </div>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
