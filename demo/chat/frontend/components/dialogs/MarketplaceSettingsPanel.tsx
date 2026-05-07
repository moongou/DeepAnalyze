"use client";

import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import {
  AppWindow,
  Copy,
  ExternalLink,
  PackageCheck,
  PackagePlus,
  Puzzle,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";

export type MarketplaceItemType = "tool" | "skill";

export interface MarketplaceItem {
  id: string;
  item_type: MarketplaceItemType;
  name: string;
  publisher: string;
  version: string;
  summary: string;
  description: string;
  category: string;
  rating: number;
  downloads: number;
  tags: string[];
  download_url: string;
  docs_url: string;
  homepage_url: string;
  install_hint: string;
  methodology: string;
  installed_by_default: boolean;
  install_status: "available" | "installed" | "disabled";
  is_installed: boolean;
  enabled: boolean;
  installed_at: string | null;
  updated_at: string | null;
  notes: string;
}

export interface MarketplaceInstalledGroup {
  key: MarketplaceItemType;
  label: string;
  count: number;
  items: MarketplaceItem[];
}

export interface MarketplaceCatalog {
  tools: MarketplaceItem[];
  skills: MarketplaceItem[];
  installed: MarketplaceItem[];
  installed_groups: MarketplaceInstalledGroup[];
  categories: {
    tool: string[];
    skill: string[];
  };
  summary: {
    tool_count: number;
    skill_count: number;
    installed_count: number;
    enabled_count: number;
  };
}

export interface MarketplaceSkillDraft {
  name: string;
  publisher: string;
  version: string;
  category: string;
  summary: string;
  description: string;
  download_url: string;
  docs_url: string;
  homepage_url: string;
  methodology: string;
}

interface MarketplaceSettingsPanelProps {
  catalog: MarketplaceCatalog | null;
  isLoading: boolean;
  isActing: boolean;
  onRefresh: () => void;
  onInstall: (itemType: MarketplaceItemType, itemId: string) => void;
  onUpdateStatus: (itemType: MarketplaceItemType, itemId: string, status: "installed" | "disabled") => void;
  onUninstall: (itemType: MarketplaceItemType, itemId: string) => void;
  onRegisterSkill: (draft: MarketplaceSkillDraft) => void;
}

const EMPTY_SKILL_DRAFT: MarketplaceSkillDraft = {
  name: "",
  publisher: "user",
  version: "1.0.0",
  category: "Custom",
  summary: "",
  description: "",
  download_url: "",
  docs_url: "",
  homepage_url: "",
  methodology: "",
};

export function MarketplaceSettingsPanel({
  catalog,
  isLoading,
  isActing,
  onRefresh,
  onInstall,
  onUpdateStatus,
  onUninstall,
  onRegisterSkill,
}: MarketplaceSettingsPanelProps) {
  const { toast } = useToast();
  const [activeTab, setActiveTab] = useState<"tool" | "skill" | "installed">("tool");
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [showRegisterForm, setShowRegisterForm] = useState(false);
  const [draft, setDraft] = useState<MarketplaceSkillDraft>(EMPTY_SKILL_DRAFT);

  const activeCategories = activeTab === "tool"
    ? (catalog?.categories.tool || [])
    : activeTab === "skill"
      ? (catalog?.categories.skill || [])
      : [];

  const filteredItems = useMemo(() => {
    const source = activeTab === "tool"
      ? (catalog?.tools || [])
      : activeTab === "skill"
        ? (catalog?.skills || [])
        : (catalog?.installed || []);
    const normalizedQuery = query.trim().toLowerCase();
    return source.filter((item) => {
      const haystack = [
        item.name,
        item.publisher,
        item.summary,
        item.description,
        item.category,
        ...(item.tags || []),
      ]
        .join(" ")
        .toLowerCase();
      const matchesQuery = !normalizedQuery || haystack.includes(normalizedQuery);
      const matchesCategory =
        selectedCategory === "all" ||
        activeTab === "installed" ||
        item.category === selectedCategory;
      return matchesQuery && matchesCategory;
    });
  }, [activeTab, catalog?.installed, catalog?.skills, catalog?.tools, query, selectedCategory]);

  const handleCopy = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      toast({ description: `${label}已复制` });
    } catch {
      toast({ description: `${label}复制失败`, variant: "destructive" });
    }
  };

  const openUrl = (url: string) => {
    if (!url) {
      return;
    }
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const resetDraft = () => {
    setDraft(EMPTY_SKILL_DRAFT);
    setShowRegisterForm(false);
  };

  const handleRegister = () => {
    if (!draft.name.trim()) {
      toast({ description: "请先填写技能名称", variant: "destructive" });
      return;
    }
    onRegisterSkill({
      ...draft,
      name: draft.name.trim(),
      publisher: draft.publisher.trim() || "user",
      category: draft.category.trim() || "Custom",
      version: draft.version.trim() || "1.0.0",
    });
    resetDraft();
  };

  const renderCardActions = (item: MarketplaceItem) => {
    const primaryDocUrl = item.docs_url || item.homepage_url || item.download_url;

    if (!item.is_installed) {
      return (
        <div className="flex flex-wrap gap-2 pt-2">
          {item.download_url ? (
            <Button type="button" size="sm" variant="outline" onClick={() => handleCopy(item.download_url, `${item.name} 下载链接`)}>
              <Copy className="h-3.5 w-3.5" />
              复制下载链接
            </Button>
          ) : null}
          {primaryDocUrl ? (
            <Button type="button" size="sm" variant="outline" onClick={() => openUrl(primaryDocUrl)}>
              <ExternalLink className="h-3.5 w-3.5" />
              打开文档
            </Button>
          ) : null}
          <Button type="button" size="sm" onClick={() => onInstall(item.item_type, item.id)} disabled={isActing}>
            <PackagePlus className="h-3.5 w-3.5" />
            安装
          </Button>
        </div>
      );
    }

    return (
      <div className="flex flex-wrap gap-2 pt-2">
        {item.download_url ? (
          <Button type="button" size="sm" variant="outline" onClick={() => handleCopy(item.download_url, `${item.name} 下载链接`)}>
            <Copy className="h-3.5 w-3.5" />
            复制下载链接
          </Button>
        ) : null}
        {primaryDocUrl ? (
          <Button type="button" size="sm" variant="outline" onClick={() => openUrl(primaryDocUrl)}>
            <ExternalLink className="h-3.5 w-3.5" />
            打开文档
          </Button>
        ) : null}
        {item.install_status === "disabled" ? (
          <Button type="button" size="sm" onClick={() => onUpdateStatus(item.item_type, item.id, "installed")} disabled={isActing}>
            <ShieldCheck className="h-3.5 w-3.5" />
            启用
          </Button>
        ) : (
          <Button type="button" size="sm" variant="outline" onClick={() => onUpdateStatus(item.item_type, item.id, "disabled")} disabled={isActing}>
            停用
          </Button>
        )}
        <Button type="button" size="sm" variant="outline" onClick={() => onUninstall(item.item_type, item.id)} disabled={isActing}>
          卸载
        </Button>
      </div>
    );
  };

  const renderMarketplaceCard = (item: MarketplaceItem) => {
    const installLabel =
      item.install_status === "installed"
        ? "已安装"
        : item.install_status === "disabled"
          ? "已停用"
          : "未安装";

    return (
      <div key={`${item.item_type}:${item.id}`} className="rounded-xl border bg-white p-4 shadow-sm dark:bg-gray-950">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <div className="text-sm font-semibold text-gray-900 dark:text-gray-50">{item.name}</div>
              <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-700 dark:bg-sky-500/10 dark:text-sky-300">
                {item.category}
              </span>
              <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${item.is_installed ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300" : "bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300"}`}>
                {installLabel}
              </span>
            </div>
            <div className="text-xs text-gray-500 dark:text-gray-400">
              {item.publisher} · {item.version} · {item.rating} 星 · {item.downloads} 下载
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
            {item.item_type === "tool" ? <Wrench className="h-4 w-4" /> : <Puzzle className="h-4 w-4" />}
            {item.item_type === "tool" ? "Tool Market" : "Skill Market"}
          </div>
        </div>

        <div className="mt-3 space-y-2 text-sm text-gray-700 dark:text-gray-300">
          <p>{item.summary}</p>
          <p className="text-xs text-gray-500 dark:text-gray-400">{item.description}</p>
          {item.install_hint ? (
            <div className="rounded-lg border border-dashed bg-gray-50 px-3 py-2 text-xs text-gray-600 dark:border-gray-800 dark:bg-gray-900/40 dark:text-gray-300">
              安装提示：{item.install_hint}
            </div>
          ) : null}
          {item.methodology ? (
            <div className="rounded-lg border border-dashed bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200">
              方法学映射：{item.methodology}
            </div>
          ) : null}
          <div className="rounded-lg border bg-gray-50 px-3 py-2 text-xs font-mono break-all text-gray-600 dark:bg-gray-900/30 dark:text-gray-300">
            下载连接：{item.download_url || "未提供"}
          </div>
          {item.tags?.length ? (
            <div className="flex flex-wrap gap-2 pt-1">
              {item.tags.map((tag) => (
                <span key={tag} className="rounded-full border px-2 py-0.5 text-[11px] text-gray-500 dark:text-gray-300">
                  {tag}
                </span>
              ))}
            </div>
          ) : null}
        </div>

        {renderCardActions(item)}
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-3">
        <button
          type="button"
          onClick={() => setActiveTab("tool")}
          className={`rounded-xl border p-4 text-left transition ${activeTab === "tool" ? "border-sky-300 bg-sky-50 dark:border-sky-500/30 dark:bg-sky-500/10" : "bg-white dark:bg-gray-950"}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Tool Market</div>
              <div className="mt-1 text-2xl font-bold">{catalog?.summary.tool_count || 0}</div>
            </div>
            <AppWindow className="h-5 w-5 text-sky-600" />
          </div>
          <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">对标受控页工具市场，集中管理导出、浏览器、多模态和办公工具入口。</div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("skill")}
          className={`rounded-xl border p-4 text-left transition ${activeTab === "skill" ? "border-emerald-300 bg-emerald-50 dark:border-emerald-500/30 dark:bg-emerald-500/10" : "bg-white dark:bg-gray-950"}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Skill Market</div>
              <div className="mt-1 text-2xl font-bold">{catalog?.summary.skill_count || 0}</div>
            </div>
            <Sparkles className="h-5 w-5 text-emerald-600" />
          </div>
          <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">沉淀 SQL-first、规模路由、证据链和报告架构等可复用分析方法学。</div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("installed")}
          className={`rounded-xl border p-4 text-left transition ${activeTab === "installed" ? "border-amber-300 bg-amber-50 dark:border-amber-500/30 dark:bg-amber-500/10" : "bg-white dark:bg-gray-950"}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Installed</div>
              <div className="mt-1 text-2xl font-bold">{catalog?.summary.installed_count || 0}</div>
            </div>
            <PackageCheck className="h-5 w-5 text-amber-600" />
          </div>
          <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">查看已安装项、启停状态和下载来源，形成统一安装态清单。</div>
        </button>
      </div>

      <div className="rounded-xl border bg-white p-4 shadow-sm dark:bg-gray-950">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <Tabs value={activeTab} onValueChange={(value) => setActiveTab(value as "tool" | "skill" | "installed")}>
            <TabsList className="grid w-full grid-cols-3 lg:w-[340px]">
              <TabsTrigger value="tool">Tool Market</TabsTrigger>
              <TabsTrigger value="skill">Skill Market</TabsTrigger>
              <TabsTrigger value="installed">Installed</TabsTrigger>
            </TabsList>
          </Tabs>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={onRefresh} disabled={isLoading || isActing}>
              {isLoading ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              刷新
            </Button>
            {activeTab === "skill" ? (
              <Button type="button" size="sm" variant="outline" onClick={() => setShowRegisterForm((prev) => !prev)}>
                <PackagePlus className="h-3.5 w-3.5" />
                {showRegisterForm ? "收起登记" : "登记技能"}
              </Button>
            ) : null}
          </div>
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_220px]">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={activeTab === "installed" ? "搜索已安装项、方法学或下载链接..." : "搜索名称、发布者、描述或标签..."} />
          <Select value={selectedCategory} onValueChange={setSelectedCategory}>
            <SelectTrigger>
              <SelectValue placeholder="全部分类" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部分类</SelectItem>
              {activeCategories.map((category) => (
                <SelectItem key={category} value={category}>
                  {category}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {activeTab === "skill" && showRegisterForm ? (
          <div className="mt-4 rounded-xl border bg-gray-50 p-4 dark:bg-gray-900/30">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label>技能名称</Label>
                <Input value={draft.name} onChange={(event) => setDraft((prev) => ({ ...prev, name: event.target.value }))} placeholder="如：Custom Fraud Heuristic" />
              </div>
              <div className="space-y-1.5">
                <Label>发布者</Label>
                <Input value={draft.publisher} onChange={(event) => setDraft((prev) => ({ ...prev, publisher: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>版本</Label>
                <Input value={draft.version} onChange={(event) => setDraft((prev) => ({ ...prev, version: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>分类</Label>
                <Input value={draft.category} onChange={(event) => setDraft((prev) => ({ ...prev, category: event.target.value }))} placeholder="Custom / SQL / Risk" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>摘要</Label>
                <Input value={draft.summary} onChange={(event) => setDraft((prev) => ({ ...prev, summary: event.target.value }))} placeholder="一句话说明技能价值" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>详细描述</Label>
                <Textarea value={draft.description} onChange={(event) => setDraft((prev) => ({ ...prev, description: event.target.value }))} className="min-h-[84px]" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>方法学说明</Label>
                <Textarea value={draft.methodology} onChange={(event) => setDraft((prev) => ({ ...prev, methodology: event.target.value }))} className="min-h-[84px]" placeholder="这个技能把什么分析方法固化下来？" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>下载链接</Label>
                <Input value={draft.download_url} onChange={(event) => setDraft((prev) => ({ ...prev, download_url: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>文档链接</Label>
                <Input value={draft.docs_url} onChange={(event) => setDraft((prev) => ({ ...prev, docs_url: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>主页链接</Label>
                <Input value={draft.homepage_url} onChange={(event) => setDraft((prev) => ({ ...prev, homepage_url: event.target.value }))} />
              </div>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={resetDraft}>取消</Button>
              <Button type="button" size="sm" onClick={handleRegister} disabled={isActing}>登记到 Skill Market</Button>
            </div>
          </div>
        ) : null}

        <Tabs value={activeTab} onValueChange={(value) => setActiveTab(value as "tool" | "skill" | "installed")} className="mt-4">
          <TabsContent value="tool" className="mt-0">
            {filteredItems.length ? (
              <div className="grid gap-4 xl:grid-cols-2">{filteredItems.map(renderMarketplaceCard)}</div>
            ) : (
              <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">未找到匹配的工具。</div>
            )}
          </TabsContent>

          <TabsContent value="skill" className="mt-0">
            {catalog?.skills.length ? (
              filteredItems.length ? (
                <div className="grid gap-4 xl:grid-cols-2">{filteredItems.map(renderMarketplaceCard)}</div>
              ) : (
                <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">未找到匹配的技能。</div>
              )
            ) : (
              <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">暂无技能，可通过上方“登记技能”添加自定义技能。</div>
            )}
          </TabsContent>

          <TabsContent value="installed" className="mt-0 space-y-4">
            {(catalog?.installed_groups || []).some((group) => group.count > 0) ? (
              (catalog?.installed_groups || [])
                .filter((group) => group.count > 0)
                .map((group) => {
                  const visibleItems = group.items.filter((item) => filteredItems.some((candidate) => candidate.id === item.id && candidate.item_type === item.item_type));
                  if (!visibleItems.length) {
                    return null;
                  }
                  return (
                    <div key={group.key} className="space-y-3 rounded-xl border p-4">
                      <div className="text-sm font-semibold text-gray-900 dark:text-gray-50">{group.label}</div>
                      <div className="grid gap-4 xl:grid-cols-2">{visibleItems.map(renderMarketplaceCard)}</div>
                    </div>
                  );
                })
            ) : (
              <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">当前暂无已安装项。</div>
            )}
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}