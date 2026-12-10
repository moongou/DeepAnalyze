"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import type { SavedDatabaseConnection } from "@/lib/database-connections";
import { searchPhysicalTables, type DescriptionContent, type DescriptionField } from "@/lib/tableDescriptions";
import type { TableDescriptionModel } from "@/hooks/useTableDescriptions";
import { ChevronDown, ChevronRight, Loader2, Plus, Trash2, Unlink } from "lucide-react";

const TEXT_PARTS: ReadonlyArray<{ key: "business_name" | "summary" | "grain" | "caliber" | "caveats"; label: string; rows: number; hint: string }> = [
  { key: "business_name", label: "业务名", rows: 1, hint: "资料里的中文名，例如“报关单明细表”" },
  { key: "summary", label: "摘要", rows: 2, hint: "这张表是什么，一两句话" },
  { key: "grain", label: "粒度", rows: 2, hint: "一行代表什么，例如“一票报关单的一个商品项”" },
  { key: "caliber", label: "口径", rows: 3, hint: "统计范围、计算规则、筛选条件、时间口径、单位" },
  { key: "caveats", label: "注意事项", rows: 2, hint: "空值、重复、时效、关联限制等" },
];

function contentOf(item: TableDescriptionModel["selected"]): DescriptionContent {
  return {
    name: item?.name || "", business_name: item?.business_name || "", aliases: [...(item?.aliases || [])],
    summary: item?.summary || "", grain: item?.grain || "", caliber: item?.caliber || "", caveats: item?.caveats || "",
    fields: (item?.fields || []).map((field) => ({ name: field.name, meaning: field.meaning, codes: field.codes })),
  };
}

const ANCHOR_LABELS: Record<string, string> = {
  paragraph: "段", line: "行", row: "行", block: "块", page: "页", sheet: "Sheet",
};

/** 把出处标记（paragraph:12#L3、sheet:字段:row:5）写成人看得懂的文字。 */
export function anchorLabel(anchor: string): string {
  const [head, ...rest] = String(anchor || "").split("#");
  const [kind, ...values] = head.split(":");
  const base = kind === "sheet" ? `Sheet「${values[0]}」第 ${values[2] || ""} 行` : `${ANCHOR_LABELS[kind] || kind} ${values.join(":")}`;
  return rest.length ? `${base}（第 ${rest.map((item) => item.replace(/^L/, "")).join("、")} 行/段）` : base;
}

/** 一条表描述的查看与编辑：内容可改，保存即记为已确认；可关联物理表、对照出处、恢复历史版本。 */
export function TableDescriptionEditor({
  model, savedDbConnections, onClose,
}: {
  model: TableDescriptionModel;
  savedDbConnections: SavedDatabaseConnection[];
  onClose: () => void;
}) {
  const { toast } = useToast();
  const item = model.selected;
  const isNew = Boolean(item && !item.id);
  const [content, setContent] = useState<DescriptionContent>(() => contentOf(item));
  const [aliases, setAliases] = useState(() => (item?.aliases || []).join("，"));
  const [expanded, setExpanded] = useState<string | null>(null);
  const [sourceId, setSourceId] = useState("");
  const [physical, setPhysical] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [suggestionNote, setSuggestionNote] = useState("");
  const [version, setVersion] = useState("");
  const section = useRef<HTMLElement | null>(null);

  // 打开或换了一条描述时滚到详情，免得点了列表却停在原地看不到。
  useEffect(() => {
    section.current?.scrollIntoView({ block: "start", behavior: "smooth" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isNew ? "new" : item?.id]);

  // 切换到另一条描述、或保存后版本变化时，重新装入表单。
  const stamp = item ? `${item.id}:${item.version}` : "";
  useEffect(() => {
    setContent(contentOf(item));
    setAliases((item?.aliases || []).join("，"));
    setExpanded(null);
    setVersion("");
    // 只在换了一条描述或保存之后重置，编辑过程中不动表单。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp]);
  // 默认数据源：已经对应上的那个优先，其次是第一个建了表目录的 MaxCompute 数据源，再不行取第一个。
  useEffect(() => {
    const linked = (item?.links || []).find((link) => savedDbConnections.some((connection) => connection.id === link.source_id));
    const preferred = savedDbConnections.find((connection) => connection.id === linked?.source_id)
      || savedDbConnections.find((connection) => connection.dbType === "maxcompute")
      || savedDbConnections[0];
    setSourceId(preferred?.id || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedDbConnections, item?.id]);

  useEffect(() => {
    if (!sourceId || !physical.trim()) {
      setSuggestions([]);
      setSuggestionNote("");
      return;
    }
    let current = true;
    const timer = window.setTimeout(() => {
      searchPhysicalTables(sourceId, physical)
        .then((result) => {
          if (!current) return;
          setSuggestions(result.names);
          setSuggestionNote(result.error ? `${result.error}请直接填写完整的物理表名。` : result.names.length ? "" : "表目录里没有名称含这段文字的表。");
        })
        .catch(() => {
          if (current) {
            setSuggestions([]);
            setSuggestionNote("");
          }
        });
    }, 300);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [sourceId, physical]);

  const dirty = useMemo(() => {
    const base = contentOf(item);
    const same = (left: string, right: string) => left.trim() === right.trim();
    const aliasesNow = aliases.split(/[，,、\n]/).map((value) => value.trim()).filter(Boolean);
    return !same(content.name, base.name) || !same(content.business_name, base.business_name)
      || !same(content.summary, base.summary) || !same(content.grain, base.grain)
      || !same(content.caliber, base.caliber) || !same(content.caveats, base.caveats)
      || aliasesNow.join("|") !== base.aliases.join("|")
      || JSON.stringify(content.fields) !== JSON.stringify(base.fields);
  }, [content, aliases, item]);

  if (!item) return null;

  const patch = (change: Partial<DescriptionContent>) => setContent((current) => ({ ...current, ...change }));
  const save = async () => {
    const aliasList = aliases.split(/[，,、\n]/).map((value) => value.trim()).filter(Boolean);
    const saved = await model.save(isNew ? null : item.id, { ...content, name: content.name.trim(), aliases: aliasList });
    if (saved) toast({ description: isNew ? "已新建表描述（已确认）。" : "已保存，记为已确认。" });
  };
  const removeField = (index: number) =>
    patch({ fields: content.fields.filter((_, position) => position !== index) });
  const updateField = (index: number, change: Partial<DescriptionField>) =>
    patch({ fields: content.fields.map((field, position) => (position === index ? { ...field, ...change } : field)) });

  return (
    <section
      ref={section} className="scroll-mt-2 space-y-4 rounded-lg border bg-white p-4 dark:bg-gray-950"
      aria-label="表描述详情"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-medium break-all">{item.name || "新表描述"}</span>
            {item.business_name ? <span className="text-sm text-gray-600 dark:text-gray-300">{item.business_name}</span> : null}
            {item.id ? (
              <span className={
                item.status === "confirmed"
                  ? "rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-200"
                  : "rounded bg-amber-100 px-1.5 py-0.5 text-[11px] text-amber-800 dark:bg-amber-900/60 dark:text-amber-200"
              }>
                {item.status === "confirmed" ? "已确认" : "待确认（模型整理，未经人工确认）"}
              </span>
            ) : null}
          </div>
          <div className="mt-1 text-xs text-gray-500 dark:text-gray-400">
            {isNew
              ? "手写的描述直接记为已确认。"
              : `${item.origin === "model" ? "由解析模型整理" : "手工新建"} · 第 ${item.version} 版 · 出处 ${item.evidence_count ?? item.evidence?.length ?? 0} 处 · 更新于 ${item.updated_at.replace("T", " ").slice(0, 16)}`}
            {dirty ? " · 有未保存的修改" : ""}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {item.id && item.versions && item.versions.length > 1 ? (
            <>
              <Select value={version} onValueChange={setVersion}>
                <SelectTrigger className="w-[150px]" aria-label="历史版本">
                  <SelectValue placeholder="历史版本" />
                </SelectTrigger>
                <SelectContent>
                  {item.versions.map((entry) => (
                    <SelectItem key={entry.version} value={String(entry.version)}>
                      第 {entry.version} 版 · {entry.note || entry.origin}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                size="sm" variant="outline" disabled={!version || model.busy}
                onClick={() => version && void model.restore(item.id, Number(version)).then((ok) => ok && toast({ description: "已恢复到所选版本。" }))}
              >
                恢复到此版本
              </Button>
            </>
          ) : null}
          <Button size="sm" variant="outline" onClick={onClose}>关闭</Button>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <label className="space-y-1 text-xs text-gray-600 dark:text-gray-400">
          <span>表名（资料里的写法）</span>
          <Input value={content.name} onChange={(event) => patch({ name: event.target.value })} placeholder="dwd_cus_decl_d" aria-label="表名" />
        </label>
        {TEXT_PARTS.slice(0, 1).map((part) => (
          <label key={part.key} className="space-y-1 text-xs text-gray-600 dark:text-gray-400">
            <span>{part.label}</span>
            <Input value={content[part.key]} onChange={(event) => patch({ [part.key]: event.target.value })} placeholder={part.hint} aria-label={part.label} />
          </label>
        ))}
        <label className="space-y-1 text-xs text-gray-600 dark:text-gray-400 md:col-span-2">
          <span>别名（用逗号或顿号分开，分析时用这些名字也能找到这张表）</span>
          <Input value={aliases} onChange={(event) => setAliases(event.target.value)} placeholder="报关单明细，进口报关单" aria-label="别名" />
        </label>
        {TEXT_PARTS.slice(1).map((part) => (
          <label key={part.key} className="space-y-1 text-xs text-gray-600 dark:text-gray-400 md:col-span-2">
            <span>{part.label}</span>
            <Textarea
              value={content[part.key]} rows={part.rows} placeholder={part.hint} aria-label={part.label}
              onChange={(event) => patch({ [part.key]: event.target.value })}
            />
          </label>
        ))}
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs text-gray-600 dark:text-gray-400">
          <span>字段释义（{content.fields.length} 个字段）</span>
          <Button size="sm" variant="outline" onClick={() => patch({ fields: [...content.fields, { name: "", meaning: "", codes: "" }] })}>
            <Plus className="mr-1 h-3.5 w-3.5" /> 添加字段
          </Button>
        </div>
        {content.fields.length === 0 ? (
          <div className="text-xs text-gray-500">还没有字段释义。</div>
        ) : (
          <div className="max-h-72 space-y-1 overflow-y-auto pr-1">
            {content.fields.map((field, index) => (
              <div key={index} className="grid grid-cols-[minmax(120px,1fr)_2fr_2fr_auto] items-center gap-2">
                <Input value={field.name} aria-label={`第 ${index + 1} 个字段名`} placeholder="字段名"
                  onChange={(event) => updateField(index, { name: event.target.value })} className="font-mono text-xs" />
                <Input value={field.meaning} aria-label={`第 ${index + 1} 个字段含义`} placeholder="含义"
                  onChange={(event) => updateField(index, { meaning: event.target.value })} className="text-xs" />
                <Input value={field.codes} aria-label={`第 ${index + 1} 个字段代码`} placeholder="代码或取值，例如 0110=一般贸易"
                  onChange={(event) => updateField(index, { codes: event.target.value })} className="text-xs" />
                <Button size="icon" variant="ghost" aria-label={`删除第 ${index + 1} 个字段`} onClick={() => removeField(index)}>
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="space-y-2 border-t pt-3">
        <div className="text-xs font-medium text-gray-700 dark:text-gray-200">对应的物理表</div>
        {item.links && item.links.length > 0 ? (
          <ul className="space-y-1 text-xs">
            {item.links.map((link) => (
              <li key={`${link.source_id}:${link.physical}`} className="flex flex-wrap items-center gap-2">
                <span className="text-gray-500 dark:text-gray-400">{link.label || link.source_id} ›</span>
                <span className="font-mono break-all">{link.physical}</span>
                <span className="rounded bg-gray-100 px-1.5 py-0.5 text-[11px] text-gray-600 dark:bg-gray-800 dark:text-gray-300">
                  {link.manual ? "人工关联" : "同名自动对应"}
                </span>
                {link.manual ? (
                  <Button size="sm" variant="ghost" disabled={model.busy} onClick={() => void model.unlinkFrom(item.id, link.source_id)}>
                    <Unlink className="mr-1 h-3.5 w-3.5" /> 取消关联
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : (
          <div className="text-xs text-amber-700 dark:text-amber-300">
            还没有对应到任何已保存的数据源：分析时不会用到这条描述。名字与物理表对不上时，可以在下面手动关联。
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Select value={sourceId} onValueChange={setSourceId}>
            <SelectTrigger className="w-[220px]" aria-label="关联到数据源">
              <SelectValue placeholder="选择数据源" />
            </SelectTrigger>
            <SelectContent>
              {savedDbConnections.length === 0 ? (
                <div className="px-2 py-2 text-xs text-gray-500">暂无已保存的数据源。</div>
              ) : (
                savedDbConnections.map((connection) => (
                  <SelectItem key={connection.id} value={connection.id}>{connection.label || connection.id}</SelectItem>
                ))
              )}
            </SelectContent>
          </Select>
          <div className="relative min-w-[220px] flex-1">
            <Input
              value={physical} list="table-description-physical-suggestions" placeholder="物理表名（输入时会从表目录里找）"
              aria-label="物理表名" onChange={(event) => setPhysical(event.target.value)}
            />
            <datalist id="table-description-physical-suggestions">
              {suggestions.map((name) => <option key={name} value={name} />)}
            </datalist>
            {suggestionNote && physical.trim() ? (
              <div className="mt-1 text-[11px] text-gray-500 dark:text-gray-400">{suggestionNote}</div>
            ) : null}
          </div>
          <Button
            size="sm" disabled={isNew || model.busy || !sourceId || !physical.trim()}
            onClick={() => void model.linkTo(item.id, sourceId, physical.trim()).then((ok) => ok && setPhysical(""))}
          >
            关联
          </Button>
        </div>
      </div>

      {item.evidence && item.evidence.length > 0 ? (
        <div className="space-y-1 border-t pt-3">
          <div className="text-xs font-medium text-gray-700 dark:text-gray-200">出处（{item.evidence.length} 处，点击可对照原文）</div>
          <ul className="space-y-1 text-xs">
            {item.evidence.map((evidence, index) => (
              <li key={`${evidence.document_id}:${evidence.anchor}:${index}`} className="rounded border border-gray-200 dark:border-gray-800">
                <button
                  type="button" className="flex w-full items-start gap-1 px-2 py-1 text-left hover:bg-gray-50 dark:hover:bg-gray-900"
                  aria-expanded={expanded === String(index)} onClick={() => setExpanded(expanded === String(index) ? null : String(index))}
                >
                  {expanded === String(index) ? <ChevronDown className="mt-0.5 h-3.5 w-3.5 shrink-0" /> : <ChevronRight className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
                  <span className="min-w-0 flex-1">
                    <span className="text-gray-500 dark:text-gray-400">{evidence.filename} · {anchorLabel(evidence.anchor)}：</span>
                    <span className="break-all">{evidence.quote}</span>
                  </span>
                </button>
                {expanded === String(index) ? (
                  <div className="border-t px-2 py-1.5 text-gray-600 dark:text-gray-300 whitespace-pre-wrap break-all">
                    {evidence.context || "原文已不在本机（资料被删除，或是从导出文件导入的），只能看到当时留下的引文。"}
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 border-t pt-3">
        <Button size="sm" disabled={model.busy || !content.name.trim()} onClick={() => void save()}>
          {model.busy ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" /> : null}
          {isNew ? "新建（记为已确认）" : "保存（记为已确认）"}
        </Button>
        {!isNew && item.status === "draft" ? (
          <Button size="sm" variant="outline" disabled={model.busy || dirty}
            onClick={() => void model.setStatusOf(item.id, "confirmed").then((ok) => ok && toast({ description: "已确认。" }))}>
            确认
          </Button>
        ) : null}
        {!isNew && item.status === "confirmed" ? (
          <Button size="sm" variant="outline" disabled={model.busy || dirty}
            onClick={() => void model.setStatusOf(item.id, "draft").then((ok) => ok && toast({ description: "已撤销确认。" }))}>
            撤销确认
          </Button>
        ) : null}
        {!isNew ? (
          <Button size="sm" variant="destructive" disabled={model.busy} onClick={() => {
            if (window.confirm(`删除“${item.name}”的表描述？出处和版本会一并删除，不影响资料原件。`)) void model.remove(item.id);
          }}>
            删除
          </Button>
        ) : null}
      </div>
    </section>
  );
}
