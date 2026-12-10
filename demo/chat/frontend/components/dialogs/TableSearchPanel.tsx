"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import { knowledgeJson } from "@/lib/knowledge-api";
import type { SavedDatabaseConnection } from "@/lib/database-connections";
import {
  ChevronDown,
  ChevronRight,
  Copy,
  Loader2,
  RefreshCw,
  Search,
  Table2,
  X,
} from "lucide-react";

const SEARCH_PATH = "/v1/table-catalog/search";
const DESCRIBE_PATH = "/v1/table-catalog/describe";
const PROGRESS_PATH = "/v1/table-catalog/progress";
const PAGE_SIZE = 50;
const OPERATOR_WORDS = /^(并且|或者|且|与|或|AND|OR|and|or|NOT|not)$/;
const SCOPE_LABELS: Record<string, string> = { "": "含", table: "表名含", field: "字段含", meaning: "释义含" };
const EXAMPLES = ["报关单 并且 企业", "字段:declaration_no", "(进口 或者 出口) 并且 -表:ods", "表:dim 并且 字段:code", "释义:金额"];
const HELP: ReadonlyArray<readonly [string, string, string]> = [
  ["空格 / 并且 / AND", "两个条件同时满足", "报关单 并且 企业"],
  ["或者 / OR / |", "满足任意一个条件", "进口 或者 出口"],
  ["( )", "给条件分组", "(舱单 或者 查验) 并且 -表:risk"],
  ["表:  字段:  释义:", "只在表名、字段名或注释与释义里找", "字段:decl_no"],
  ["-词", "排除", "-表:tmp"],
  ["\"引号\"", "按原样整体匹配", "\"报关单号\""],
];

type Match = { term: string; scope?: string; fields?: string[]; texts?: string[]; table?: boolean };
type ResultItem = {
  name: string;
  comment?: string;
  subject?: string;
  column_count?: number;
  fields_known?: boolean;
  partition_keys?: string[];
  matches?: Match[];
};
type SearchResponse = {
  ok: boolean;
  error?: string;
  total: number;
  offset: number;
  limit: number;
  parsed?: string;
  items: ResultItem[];
  progress?: { total?: number; fields_known?: number; coverage?: number };
};
type ProgressResponse = {
  ok: boolean;
  error?: string;
  supported?: boolean;
  source_label?: string;
  running?: boolean;
  names_stale?: boolean;
  catalog_ready?: boolean;
  progress?: { total?: number; fields_known?: number; coverage?: number; failed?: number; batch?: string };
  /** 这个数据源里有表业务描述的表数（已确认的其中多少张） */
  descriptions?: { with_description?: number; confirmed_descriptions?: number };
};
type DescribeColumn = { name: string; type: string; comment?: string; is_partition?: boolean };
type DescribeResponse = {
  ok: boolean;
  error?: string;
  name?: string;
  comment?: string;
  column_count?: number;
  partition_keys?: string[];
  columns?: DescribeColumn[];
};

const SCOPE_IN_WORD = /^(表名|表|字段|列|释义|注释|含义|table|field|column|comment|meaning)\s*[:：]/i;
const SCOPE_OF_PREFIX: Record<string, string> = { "表:": "table", "字段:": "field", "释义:": "meaning" };

/** 检索词开头的限定属于哪一类（表名、字段、释义）；没有限定时返回 null。 */
function scopeKey(word: string): string | null {
  const match = word.match(SCOPE_IN_WORD);
  if (!match) return null;
  const name = match[1].toLowerCase();
  if (name === "表名" || name === "表" || name === "table") return "table";
  if (name === "字段" || name === "列" || name === "field" || name === "column") return "field";
  return "meaning";
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** 把检索词在文本里标出来；匹配来自同义词扩展时文本里没有原词，就不标。 */
function Highlight({ text, terms }: { text: string; terms: string[] }) {
  const unique = Array.from(new Set(terms.map((term) => term.trim()).filter(Boolean))).sort((a, b) => b.length - a.length);
  if (!text || !unique.length) return <>{text}</>;
  const pattern = new RegExp(`(${unique.map(escapeRegExp).join("|")})`, "gi");
  const parts = String(text).split(pattern);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <mark key={index} className="rounded bg-yellow-200 px-0.5 dark:bg-yellow-900/70">{part}</mark>
        ) : (
          part
        ),
      )}
    </>
  );
}

function historyKey(user?: string | null) {
  return `deepanalyze.tableSearch.history.${user || "guest"}`;
}

function readHistory(user?: string | null): string[] {
  if (typeof window === "undefined") return [];
  try {
    const parsed = JSON.parse(window.localStorage.getItem(historyKey(user)) || "[]");
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string").slice(0, 8) : [];
  } catch {
    return [];
  }
}

function Chip({ children, onClick, title }: { children: React.ReactNode; onClick: () => void; title?: string }) {
  return (
    <button
      type="button"
      title={title}
      onClick={onClick}
      className="rounded border bg-gray-50 px-2 py-1 font-mono text-xs hover:bg-gray-100 dark:bg-gray-900 dark:hover:bg-gray-800"
    >
      {children}
    </button>
  );
}

export function TableSearchPanel({
  currentUser,
  savedDbConnections,
}: {
  currentUser?: string | null;
  savedDbConnections: SavedDatabaseConnection[];
}) {
  const { toast } = useToast();
  const connections = useMemo(() => (savedDbConnections || []).filter((item) => item?.id), [savedDbConnections]);
  const [sourceId, setSourceId] = useState("");
  const [query, setQuery] = useState("");
  const [expand, setExpand] = useState(true);
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<(SearchResponse & { query?: string; live?: boolean }) | null>(null);
  const [searching, setSearching] = useState(false);
  const [progress, setProgress] = useState<ProgressResponse | null>(null);
  const [progressError, setProgressError] = useState("");
  const [starting, setStarting] = useState(false);
  const [history, setHistory] = useState<string[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);
  const requestSeq = useRef(0);
  const pendingCaret = useRef<number | null>(null);
  const wasRunning = useRef(false);
  const liveTimer = useRef<number | null>(null);

  // 快捷插入后，等输入框显示新内容再把光标放好；下一次点击读到的就是新光标位置。
  useLayoutEffect(() => {
    if (pendingCaret.current === null) return;
    const position = pendingCaret.current;
    pendingCaret.current = null;
    inputRef.current?.focus();
    inputRef.current?.setSelectionRange(position, position);
  }, [query]);

  useEffect(() => {
    setHistory(readHistory(currentUser));
  }, [currentUser]);

  useEffect(() => {
    if (!connections.length) {
      setSourceId("");
      return;
    }
    if (!connections.some((item) => item.id === sourceId)) {
      const preferred = connections.find((item) => String(item.dbType || "").toLowerCase() === "maxcompute");
      setSourceId((preferred || connections[0]).id);
    }
  }, [connections, sourceId]);

  const loadProgress = useCallback(async (start: boolean) => {
    if (!sourceId) return;
    try {
      const data = await knowledgeJson<ProgressResponse>(
        `${PROGRESS_PATH}?source_id=${encodeURIComponent(sourceId)}${start ? "&start=1" : ""}`,
      );
      setProgress(data);
      setProgressError("");
    } catch (error) {
      setProgress(null);
      setProgressError(error instanceof Error ? error.message : "请求失败");
    }
  }, [sourceId]);

  // 打开某个数据源就顺带把表目录建起来；建的过程中定时刷新进度。
  useEffect(() => {
    setResult(null);
    setProgress(null);
    setProgressError("");
    if (!sourceId) return;
    let cancelled = false;
    (async () => {
      try {
        const data = await knowledgeJson<ProgressResponse>(`${PROGRESS_PATH}?source_id=${encodeURIComponent(sourceId)}&start=1`);
        if (!cancelled) setProgress(data);
      } catch (error) {
        if (!cancelled) {
          setProgress(null);
          setProgressError(error instanceof Error ? error.message : "请求失败");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sourceId]);

  const running = Boolean(progress?.running);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => { void loadProgress(false); }, 3000);
    return () => window.clearInterval(timer);
  }, [running, loadProgress]);

  const remember = useCallback((text: string) => {
    const next = [text, ...readHistory(currentUser).filter((item) => item !== text)].slice(0, 8);
    try {
      window.localStorage.setItem(historyKey(currentUser), JSON.stringify(next));
    } catch {
      // 本机存储不可用时只是不记最近检索
    }
    setHistory(next);
  }, [currentUser]);

  const runSearch = useCallback(async (text: string, nextOffset = 0, record = true) => {
    const trimmed = text.trim();
    if (!sourceId || !trimmed) {
      setResult(null);
      return;
    }
    const seq = ++requestSeq.current;
    setSearching(true);
    try {
      const data = await knowledgeJson<SearchResponse>(SEARCH_PATH, {
        method: "POST",
        body: JSON.stringify({ source_id: sourceId, query: trimmed, expand, limit: PAGE_SIZE, offset: nextOffset }),
      });
      if (seq !== requestSeq.current) return;
      setResult({ ...data, query: trimmed, live: !record });
      setOffset(nextOffset);
      if (data.ok && record) remember(trimmed);
    } catch (error) {
      if (seq !== requestSeq.current) return;
      setResult({
        ok: false, error: error instanceof Error ? error.message : "检索失败，请稍后重试。", total: 0, offset: nextOffset,
        limit: PAGE_SIZE, items: [], query: trimmed, live: !record,
      });
    } finally {
      if (seq === requestSeq.current) setSearching(false);
    }
  }, [sourceId, expand, remember]);

  /** 快捷插入：并且/或者接在光标处；限定和排除加在光标前一个词（或选中的词）上；括号包住选中内容或光标前一个词。 */
  const insert = useCallback((kind: "and" | "or" | "prefix" | "exclude" | "group", prefix = "") => {
    const input = inputRef.current;
    const start = input?.selectionStart ?? query.length;
    const end = input?.selectionEnd ?? query.length;
    const before = query.slice(0, start);
    // 没有选中内容时，要处理的是光标前那个词；选中了内容时以选中的词为准。
    const selected = end > start ? query.slice(start, end) : "";
    const word = selected ? null : before.match(/([^\s()]+)(\s*)$/);
    const wordStart = word ? before.length - word[0].length : start;
    const bare = selected || (word ? word[1] : "");
    const trailing = word ? word[2] : "";
    const wordEnd = word ? wordStart + word[0].length : Math.max(end, start + bare.length);
    let next = query;
    let caret = start;
    if (kind === "and" || kind === "or") {
      const glue = kind === "and" ? " 并且 " : " 或者 ";
      const head = before.replace(/\s+$/, "");
      next = `${head}${glue}${query.slice(end).replace(/^\s+/, "")}`;
      caret = head.length + glue.length;
    } else if (kind === "group") {
      const from = selected ? start : wordStart;
      next = bare
        ? `${query.slice(0, from)}(${bare})${query.slice(wordEnd)}`
        : `${before.replace(/\s+$/, "")}()${query.slice(end)}`;
      caret = from + (bare ? bare.length + 2 : 1);
    } else if (bare && !OPERATOR_WORDS.test(bare.replace(/^-/, ""))) {
      // 光标前的词可能已经带排除号或限定：-risk 再点“表:”要变成 -表:risk；换一种限定只替换限定本身；重复点击不加两遍。
      const excluded = bare.startsWith("-");
      const inner = excluded ? bare.slice(1) : bare;
      const scoped = scopeKey(inner);
      const rest = scoped ? inner.slice(inner.match(SCOPE_IN_WORD)![0].length) : inner;
      const done = kind === "exclude" ? excluded : scoped === SCOPE_OF_PREFIX[prefix];
      if (rest && done) {
        caret = wordEnd - trailing.length;
      } else if (rest) {
        const replacement = kind === "exclude" ? `-${inner}` : `${excluded ? "-" : ""}${prefix}${rest}`;
        next = `${query.slice(0, wordStart)}${replacement}${trailing}${query.slice(wordEnd)}`;
        caret = wordStart + replacement.length;
      } else {
        next = `${query.slice(0, wordStart)}${prefix}${trailing}${query.slice(wordEnd)}`;
        caret = wordStart + prefix.length;
      }
    } else {
      // 前面没有可以加限定的词（或紧跟着“并且”这类连接词）：在光标处直接插入。
      const head = before.replace(/\s+$/, "");
      const gap = head && !head.endsWith("(") ? " " : "";
      next = `${head}${gap}${prefix}${query.slice(end).replace(/^\s+/, "")}`;
      caret = head.length + gap.length + prefix.length;
    }
    pendingCaret.current = caret;
    setQuery(next);
  }, [query]);

  // 边输入边检索：停顿 300 毫秒自动查一次；回车或点“检索”才记入最近检索。
  useEffect(() => {
    const trimmed = query.trim();
    if (!sourceId || !trimmed) return;
    liveTimer.current = window.setTimeout(() => {
      liveTimer.current = null;
      void runSearch(trimmed, 0, false);
    }, 300);
    return () => {
      if (liveTimer.current !== null) window.clearTimeout(liveTimer.current);
    };
  }, [query, sourceId, runSearch]);

  const searchNow = useCallback(() => {
    if (liveTimer.current !== null) {
      window.clearTimeout(liveTimer.current);
      liveTimer.current = null;
    }
    void runSearch(query, 0, true);
  }, [query, runSearch]);
  // 后台补齐刚结束时，用当前检索式再查一次：补齐过程中字段名不全，结果会偏少。
  useEffect(() => {
    if (wasRunning.current && !running && query.trim()) void runSearch(query, 0, false);
    wasRunning.current = running;
  }, [running, query, runSearch]);

  const copyName = useCallback(async (name: string) => {
    try {
      await navigator.clipboard.writeText(name);
      toast({ description: `已复制表名 ${name}` });
    } catch {
      toast({ description: `表名：${name}`, variant: "destructive" });
    }
  }, [toast]);

  const restartBuild = useCallback(async () => {
    setStarting(true);
    await loadProgress(true);
    setStarting(false);
  }, [loadProgress]);

  const describe = useCallback(async (name: string) => {
    return knowledgeJson<DescribeResponse>(DESCRIBE_PATH, {
      method: "POST", body: JSON.stringify({ source_id: sourceId, name }),
    });
  }, [sourceId]);

  const total = result?.total || 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const terms = useMemo(() => Array.from(new Set((result?.items || []).flatMap((item) => (item.matches || []).map((match) => match.term)))), [result]);
  const coverage = progress?.progress;
  const percent = coverage?.total ? Math.round(100 * (coverage.fields_known || 0) / coverage.total) : 0;

  return (
    <div className="space-y-4 p-1">
      <section className="space-y-3 rounded-lg border bg-white p-4 dark:bg-gray-950">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="text-sm font-medium">数据表检索</div>
            <div className="text-xs text-gray-500 dark:text-gray-400">
              在表名、字段名、注释和知识释义里模糊查找；多个词用“并且”“或者”组合，可加括号、限定范围、排除。
              智能体找表用的是同一份表目录。
            </div>
          </div>
          <Select value={sourceId} onValueChange={setSourceId}>
            <SelectTrigger className="w-[280px] shrink-0" aria-label="选择数据源">
              <SelectValue placeholder="选择数据源" />
            </SelectTrigger>
            <SelectContent>
              {connections.length === 0 ? (
                <div className="px-2 py-2 text-xs text-gray-500">暂无已保存的数据源，请先在“数据库设置”里添加。</div>
              ) : (
                connections.map((connection) => (
                  <SelectItem key={connection.id} value={connection.id}>
                    {connection.label || connection.id}
                  </SelectItem>
                ))
              )}
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-gray-600 dark:text-gray-400">
          <Table2 className="h-4 w-4" />
          {progress === null ? (
            <span>
              {!sourceId
                ? "选择数据源后开始建立表目录。"
                : progressError
                  ? `表目录暂不可用（${progressError}）。服务端更新后需要重启后端才会加载此功能。`
                  : "正在读取表目录状态…"}
            </span>
          ) : progress.ok === false ? (
            <span className="text-amber-700 dark:text-amber-400">{progress.error || "这类数据源暂不支持表目录检索。"}</span>
          ) : (
            <>
              <span>
                {progress.source_label ? `${progress.source_label}：` : ""}
                {coverage?.total ? `共 ${coverage.total} 张表，字段名已知 ${coverage.fields_known} 张（${percent}%）` : "表目录尚未建立"}
                {(progress.descriptions?.with_description ?? 0) > 0
                  ? `，有表业务描述的表 ${progress.descriptions?.with_description} 张（已确认 ${progress.descriptions?.confirmed_descriptions ?? 0} 张）`
                  : ""}
              </span>
              {running ? (
                <span className="inline-flex items-center gap-1 text-blue-700 dark:text-blue-400">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> 后台补齐中，进度会自动刷新
                </span>
              ) : null}
              <Button size="sm" variant="outline" className="h-7 px-2 text-xs" onClick={() => { void restartBuild(); }} disabled={starting || running || !sourceId}>
                <RefreshCw className={`mr-1 h-3.5 w-3.5 ${starting ? "animate-spin" : ""}`} />
                {coverage?.total ? "刷新表名并补齐" : "建立表目录"}
              </Button>
            </>
          )}
        </div>

        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
            <Input
              ref={inputRef}
              value={query}
              autoFocus
              aria-label="数据表检索式"
              placeholder="输入检索词后回车，例如：报关单 并且 企业　或　字段:decl_no"
              className="h-10 pl-9 pr-9 text-base"
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  searchNow();
                }
              }}
            />
            {query ? (
              <button
                type="button"
                aria-label="清空检索式"
                onClick={() => { setQuery(""); setResult(null); inputRef.current?.focus(); }}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"
              >
                <X className="h-4 w-4" />
              </button>
            ) : null}
          </div>
          <Button className="h-10 px-5" onClick={searchNow} disabled={searching || !query.trim() || !sourceId}>
            {searching ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Search className="mr-2 h-4 w-4" />}
            检索
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-gray-500 dark:text-gray-400">快捷插入：</span>
          <Chip onClick={() => insert("and")} title="两个条件同时满足">并且</Chip>
          <Chip onClick={() => insert("or")} title="满足任意一个条件">或者</Chip>
          <Chip onClick={() => insert("prefix", "表:")} title="只在表名里找">表:</Chip>
          <Chip onClick={() => insert("prefix", "字段:")} title="只在字段名里找">字段:</Chip>
          <Chip onClick={() => insert("prefix", "释义:")} title="只在注释和知识释义里找">释义:</Chip>
          <Chip onClick={() => insert("exclude", "-")} title="排除这个条件">排除 -</Chip>
          <Chip onClick={() => insert("group")} title="给选中的条件加括号">( )</Chip>
          <label className="ml-auto flex items-center gap-1.5 text-gray-600 dark:text-gray-400">
            <Checkbox checked={expand} onCheckedChange={(checked) => setExpand(checked === true)} aria-label="同义词扩展" />
            同义词扩展（企业 → company 等）
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-gray-500 dark:text-gray-400">示例：</span>
          {EXAMPLES.map((example) => (
            <Chip key={example} onClick={() => { setQuery(example); void runSearch(example, 0, true); }} title={example}>{example}</Chip>
          ))}
        </div>
        {history.length ? (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-gray-500 dark:text-gray-400">最近：</span>
            {history.map((item) => (
              <Chip key={item} onClick={() => { setQuery(item); void runSearch(item, 0, true); }} title={item}>{item}</Chip>
            ))}
          </div>
        ) : null}
      </section>

      {result === null ? (
        <section className="rounded-lg border bg-white p-4 text-sm dark:bg-gray-950">
          <div className="mb-2 font-medium">怎么写</div>
          <table className="w-full text-xs">
            <tbody>
              {HELP.map(([writing, meaning, example]) => (
                <tr key={writing} className="border-b last:border-0 dark:border-gray-800">
                  <td className="py-1.5 pr-3 font-mono whitespace-nowrap">{writing}</td>
                  <td className="py-1.5 pr-3 text-gray-600 dark:text-gray-400">{meaning}</td>
                  <td className="py-1.5 font-mono text-gray-500 dark:text-gray-400">{example}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 text-xs text-gray-500 dark:text-gray-400">
            不写限定时，表名、字段名、注释和知识释义都会找；命中结果会列出对上的字段名，点“字段”可展开该表的全部字段。
          </div>
        </section>
      ) : result.ok === false ? (
        <section
          className={`space-y-2 rounded-lg border p-4 text-sm ${
            result.live
              ? "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200"
              : "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300"
          }`}
        >
          <div>{result.error || "检索式没有执行。"}</div>
          <div className="text-xs">多个条件之间用“并且”或“或者”连接；括号要成对；限定写成“字段:名称”。</div>
        </section>
      ) : (
        <section className="rounded-lg border bg-white dark:bg-gray-950">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3 text-sm dark:border-gray-800">
            <div className="min-w-0">
              {result.parsed ? (
                <>
                  理解为：<span className="font-medium">{result.parsed}</span>
                </>
              ) : null}
              <span className="ml-3 text-gray-500 dark:text-gray-400">共命中 {total} 张表</span>
            </div>
            {pages > 1 ? (
              <div className="flex items-center gap-2 text-xs">
                <Button size="sm" variant="outline" disabled={searching || offset === 0} onClick={() => { void runSearch(result.query || "", offset - PAGE_SIZE, false); }}>上一页</Button>
                <span>第 {Math.floor(offset / PAGE_SIZE) + 1} / {pages} 页</span>
                <Button size="sm" variant="outline" disabled={searching || offset + PAGE_SIZE >= total} onClick={() => { void runSearch(result.query || "", offset + PAGE_SIZE, false); }}>下一页</Button>
              </div>
            ) : null}
          </div>
          {result.progress && typeof result.progress.coverage === "number" && result.progress.coverage < 1 ? (
            <div className="border-b bg-amber-50 px-4 py-2 text-xs text-amber-800 dark:border-gray-800 dark:bg-amber-950/40 dark:text-amber-200">
              表目录还在补齐：字段名已知 {result.progress.fields_known ?? 0} / {result.progress.total ?? 0} 张，下面的结果只覆盖已读到的表；补齐完成后会自动重新检索。
            </div>
          ) : null}
          {result.items.length === 0 ? (
            <div className="px-4 py-8 text-center text-sm text-gray-500 dark:text-gray-400">
              没有找到符合条件的表。可以减少条件、换个写法，或关掉“同义词扩展”再试。
            </div>
          ) : (
            <ul>
              {result.items.map((item) => (
                <ResultRow key={item.name} item={item} terms={terms} onCopy={copyName} describe={describe} />
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}

function ResultRow({
  item, terms, onCopy, describe,
}: {
  item: ResultItem;
  terms: string[];
  onCopy: (name: string) => void;
  describe: (name: string) => Promise<DescribeResponse>;
}) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<DescribeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const matches = item.matches || [];

  const toggle = useCallback(async () => {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (detail || loading) return;
    setLoading(true);
    try {
      const data = await describe(item.name);
      setDetail(data);
      setError(data.ok === false ? data.error || "读取字段失败。" : "");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "读取字段失败。");
    } finally {
      setLoading(false);
    }
  }, [open, detail, loading, describe, item.name]);

  const needle = filter.trim().toLowerCase();
  const columns = (detail?.columns || []).filter((column) => !needle
    || column.name.toLowerCase().includes(needle)
    || (column.comment || "").toLowerCase().includes(needle));

  return (
    <li className="border-b last:border-0 dark:border-gray-800">
      <div className="flex flex-wrap items-start gap-2 px-4 py-3">
        <button type="button" aria-label={open ? "收起字段" : "展开全部字段"} onClick={() => { void toggle(); }} className="mt-0.5 rounded p-0.5 text-gray-500 hover:text-gray-900 dark:hover:text-gray-100">
          {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="break-all font-mono text-sm font-semibold">
              <Highlight text={item.name} terms={terms} />
            </span>
            {item.comment ? (
              <span className="text-xs text-gray-600 dark:text-gray-400">
                <Highlight text={item.comment} terms={terms} />
              </span>
            ) : null}
            <button type="button" aria-label={`复制表名 ${item.name}`} onClick={() => onCopy(item.name)} className="rounded p-1 text-gray-400 hover:text-gray-700 dark:hover:text-gray-200" title="复制表名">
              <Copy className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-500 dark:text-gray-400">
            <span>{item.fields_known === false ? "字段未知" : `${item.column_count ?? 0} 个字段`}</span>
            {item.partition_keys?.length ? <span>分区 {item.partition_keys.join("、")}</span> : null}
            {item.subject ? <span>主题 {item.subject}</span> : null}
          </div>
          <div className="mt-2 space-y-1.5">
            {matches.map((match, index) => (
              <div key={`${match.term}-${index}`} className="flex flex-wrap items-start gap-1.5 text-xs">
                <span className="rounded bg-blue-50 px-1.5 py-0.5 font-mono text-blue-800 dark:bg-blue-950 dark:text-blue-200">
                  {SCOPE_LABELS[match.scope || ""]} {match.term}
                </span>
                {match.table ? <span className="text-gray-600 dark:text-gray-400">表名</span> : null}
                {(match.fields || []).slice(0, 8).map((field) => (
                  <span key={field} className="rounded border px-1.5 py-0.5 font-mono text-gray-700 dark:border-gray-700 dark:text-gray-300">
                    <Highlight text={field} terms={[match.term]} />
                  </span>
                ))}
                {(match.fields || []).length > 8 ? <span className="text-gray-500">等 {match.fields?.length} 个字段</span> : null}
                {(match.texts || []).slice(0, 2).map((text) => (
                  <span key={text} className="text-gray-600 dark:text-gray-400">
                    <Highlight text={text} terms={[match.term]} />
                  </span>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
      {open ? (
        <div className="space-y-2 bg-gray-50 px-4 py-3 text-xs dark:bg-gray-900/40">
          {loading ? (
            <div className="inline-flex items-center gap-1.5 text-gray-500"><Loader2 className="h-3.5 w-3.5 animate-spin" /> 正在读取字段…</div>
          ) : null}
          {error ? <div className="text-red-700 dark:text-red-400">{error}</div> : null}
          {detail?.columns ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-gray-500 dark:text-gray-400">
                  共 {detail.column_count ?? detail.columns.length} 个字段{detail.partition_keys?.length ? `，分区 ${detail.partition_keys.join("、")}` : ""}
                  {needle ? `，符合“${filter.trim()}”的 ${columns.length} 个` : ""}
                </span>
                <Input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="按字段名或注释过滤" className="h-7 w-56 text-xs" aria-label="过滤字段" />
              </div>
              <div className="max-h-80 overflow-auto rounded border dark:border-gray-800">
                <table className="w-full">
                  <thead className="sticky top-0 bg-gray-100 text-left dark:bg-gray-900">
                    <tr>
                      <th className="px-2 py-1.5 font-medium">字段</th>
                      <th className="px-2 py-1.5 font-medium">类型</th>
                      <th className="px-2 py-1.5 font-medium">注释</th>
                    </tr>
                  </thead>
                  <tbody>
                    {columns.map((column) => (
                      <tr key={column.name} className="border-t dark:border-gray-800">
                        <td className="whitespace-nowrap px-2 py-1 font-mono">
                          <Highlight text={column.name} terms={needle ? [filter.trim()] : terms} />
                          {column.is_partition ? <span className="ml-1 rounded bg-amber-100 px-1 dark:bg-amber-950">分区</span> : null}
                        </td>
                        <td className="whitespace-nowrap px-2 py-1 text-gray-600 dark:text-gray-400">{column.type || "-"}</td>
                        <td className="px-2 py-1 text-gray-600 dark:text-gray-400"><Highlight text={column.comment || ""} terms={terms} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}
