"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  Check,
  Database,
  Focus,
  GitBranch,
  Grip,
  KeyRound,
  Link2,
  ListChecks,
  Maximize,
  Minus,
  Plus,
  RefreshCw,
  Search,
  Table2,
  X,
} from "lucide-react";

interface SchemaColumn {
  name: string;
  type: string;
  nullable?: boolean;
  is_pk?: boolean;
  is_partition?: boolean;
  definition?: string;
}

interface SchemaTable {
  id: string;
  schema?: string;
  name: string;
  display_name?: string;
  row_count?: number | null;
  business_domain?: string;
  table_kind?: string;
  importance_score?: number;
  columns: SchemaColumn[];
}

interface SchemaRelationship {
  id: string;
  name: string;
  source_table_id: string;
  source_columns: string[];
  target_table_id: string;
  target_columns: string[];
  relationship_type?: string;
}

interface SchemaGraph {
  source_label?: string;
  db_type?: string;
  protocol_type?: string;
  database?: string;
  generated_at?: string;
  summary?: string;
  large_graph?: boolean;
  truncated?: boolean;
  total_table_count?: number;
  render_limit_hint?: number;
  metadata_strategy?: string;
  domain_groups?: Array<{
    domain: string;
    table_count: number;
    column_count?: number;
    fact_count?: number;
    dimension_count?: number;
    temporary_count?: number;
    core_tables?: Array<{ name: string; importance_score?: number; table_kind?: string }>;
  }>;
  tables: SchemaTable[];
  relationships: SchemaRelationship[];
}

interface DatabaseRelationshipDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  graph: SchemaGraph | null;
  loading: boolean;
  onRefresh: () => void;
}

const CARD_WIDTH = 260;
const CARD_HEIGHT = 196;
const HORIZONTAL_GAP = 96;
const VERTICAL_GAP = 78;
const CANVAS_PADDING = 44;
const DEFAULT_LARGE_GRAPH_RENDER_LIMIT = 120;
const MIN_SCALE = 0.15;
const MAX_SCALE = 3;

type LayoutMode = "relationship" | "schema" | "grid";
type SidePanelTab = "relationships" | "table";

const LAYOUT_MODES: Array<{ id: LayoutMode; label: string }> = [
  { id: "relationship", label: "关系优先" },
  { id: "schema", label: "按 Schema" },
  { id: "grid", label: "网格平铺" },
];

function createSearchMatcher(query: string) {
  const normalizedQuery = query.trim();
  if (!normalizedQuery) {
    return () => true;
  }
  let regex: RegExp | null = null;
  if (normalizedQuery.startsWith("/") && normalizedQuery.lastIndexOf("/") > 0) {
    const lastSlash = normalizedQuery.lastIndexOf("/");
    const pattern = normalizedQuery.slice(1, lastSlash);
    const flags = normalizedQuery.slice(lastSlash + 1) || "i";
    try {
      regex = new RegExp(pattern, flags.includes("i") ? flags : `${flags}i`);
    } catch {
      regex = null;
    }
  }
  const lowerNeedle = normalizedQuery.toLowerCase();
  const fuzzyChars = lowerNeedle.replace(/\s+/g, "").split("");
  return (text: string) => {
    const haystack = text.toLowerCase();
    if (regex?.test(text)) return true;
    if (haystack.includes(lowerNeedle)) return true;
    let cursor = 0;
    for (const char of fuzzyChars) {
      cursor = haystack.indexOf(char, cursor);
      if (cursor < 0) return false;
      cursor += 1;
    }
    return fuzzyChars.length > 1;
  };
}

function buildBaseTablePositions(
  tables: SchemaTable[],
  relationships: SchemaRelationship[],
  layoutMode: LayoutMode
) {
  const positions: Record<string, { x: number; y: number }> = {};
  if (!tables.length) {
    return positions;
  }

  if (layoutMode === "schema") {
    const grouped = new Map<string, SchemaTable[]>();
    tables.forEach((table) => {
      const schemaKey = table.schema || "default";
      const bucket = grouped.get(schemaKey) || [];
      bucket.push(table);
      grouped.set(schemaKey, bucket);
    });
    Array.from(grouped.entries())
      .sort(([left], [right]) => left.localeCompare(right))
      .forEach(([_, group], groupIndex) => {
        group.forEach((table, tableIndex) => {
          positions[table.id] = {
            x: CANVAS_PADDING + groupIndex * (CARD_WIDTH + HORIZONTAL_GAP + 34),
            y: CANVAS_PADDING + tableIndex * (CARD_HEIGHT + VERTICAL_GAP * 0.8),
          };
        });
      });
    return positions;
  }

  if (layoutMode === "relationship") {
    const degrees = new Map<string, number>();
    relationships.forEach((relationship) => {
      degrees.set(relationship.source_table_id, (degrees.get(relationship.source_table_id) || 0) + 1);
      degrees.set(relationship.target_table_id, (degrees.get(relationship.target_table_id) || 0) + 1);
    });
    const strong = tables.filter((table) => (degrees.get(table.id) || 0) >= 2);
    const linked = tables.filter((table) => (degrees.get(table.id) || 0) === 1);
    const isolated = tables.filter((table) => (degrees.get(table.id) || 0) === 0);
    [strong, linked, isolated].forEach((bucket, columnIndex) => {
      bucket.forEach((table, rowIndex) => {
        positions[table.id] = {
          x: CANVAS_PADDING + columnIndex * (CARD_WIDTH + HORIZONTAL_GAP + 50),
          y: CANVAS_PADDING + rowIndex * (CARD_HEIGHT + VERTICAL_GAP * 0.75),
        };
      });
    });
    return positions;
  }

  const columnCount = Math.max(1, Math.ceil(Math.sqrt(Math.max(tables.length, 1))));
  tables.forEach((table, index) => {
    const columnIndex = index % columnCount;
    const rowIndex = Math.floor(index / columnCount);
    positions[table.id] = {
      x: CANVAS_PADDING + columnIndex * (CARD_WIDTH + HORIZONTAL_GAP),
      y: CANVAS_PADDING + rowIndex * (CARD_HEIGHT + VERTICAL_GAP),
    };
  });
  return positions;
}

export function DatabaseRelationshipDialog({
  open,
  onOpenChange,
  graph,
  loading,
  onRefresh,
}: DatabaseRelationshipDialogProps) {
  const [query, setQuery] = useState("");
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const [layoutMode, setLayoutMode] = useState<LayoutMode>("relationship");
  const [manualPositions, setManualPositions] = useState<Record<string, { x: number; y: number }>>({});
  const [draggingTableId, setDraggingTableId] = useState<string | null>(null);
  const [pinnedTableIds, setPinnedTableIds] = useState<Set<string> | null>(null);
  const [showTablePicker, setShowTablePicker] = useState(false);
  const [pickerQuery, setPickerQuery] = useState("");
  const [scale, setScale] = useState(1);
  const [pan, setPan] = useState({ x: CANVAS_PADDING, y: CANVAS_PADDING });
  const [sidePanelTab, setSidePanelTab] = useState<SidePanelTab>("relationships");
  const [focusMode, setFocusMode] = useState(false);
  const dragStateRef = useRef<{
    tableId: string;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    dragStartScale: number;
  } | null>(null);
  const panStateRef = useRef<{ startX: number; startY: number; originX: number; originY: number } | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const scaleRef = useRef(1);
  scaleRef.current = scale;

  const allTables = useMemo(() => graph?.tables || [], [graph?.tables]);

  const searchMatchedTables = useMemo(() => {
    if (!query.trim()) return allTables;
    const matches = createSearchMatcher(query);
    return allTables.filter((table) => {
      const tableText = `${table.display_name || table.name} ${table.schema || ""} ${table.business_domain || ""} ${table.table_kind || ""}`;
      const columnText = (table.columns || []).map((column) => `${column.name} ${column.definition || ""}`).join(" ");
      return matches(`${tableText} ${columnText}`);
    });
  }, [allTables, query]);

  const pinnedFilteredTables = useMemo(() => {
    if (pinnedTableIds === null) return searchMatchedTables;
    return searchMatchedTables.filter((table) => pinnedTableIds.has(table.id));
  }, [searchMatchedTables, pinnedTableIds]);

  const neighborIds = useMemo(() => {
    if (!selectedTableId) return null;
    const ids = new Set<string>();
    (graph?.relationships || []).forEach((relationship) => {
      if (relationship.source_table_id === selectedTableId) ids.add(relationship.target_table_id);
      if (relationship.target_table_id === selectedTableId) ids.add(relationship.source_table_id);
    });
    return ids;
  }, [selectedTableId, graph?.relationships]);

  const focusFilteredTables = useMemo(() => {
    if (!focusMode || !neighborIds) return pinnedFilteredTables;
    return pinnedFilteredTables.filter((table) => table.id === selectedTableId || neighborIds.has(table.id));
  }, [pinnedFilteredTables, neighborIds, focusMode, selectedTableId]);

  const renderLimit = Number(graph?.render_limit_hint || (graph?.large_graph ? DEFAULT_LARGE_GRAPH_RENDER_LIMIT : 0)) || Number.MAX_SAFE_INTEGER;
  const effectiveRenderLimit = pinnedTableIds === null ? renderLimit : Number.MAX_SAFE_INTEGER;
  const filteredTables = useMemo(
    () => focusFilteredTables.slice(0, effectiveRenderLimit),
    [focusFilteredTables, effectiveRenderLimit]
  );
  const hiddenFilteredCount = Math.max(0, focusFilteredTables.length - filteredTables.length);

  const filteredTableIds = useMemo(
    () => new Set(filteredTables.map((table) => table.id)),
    [filteredTables]
  );

  const visibleRelationships = useMemo(() => {
    return (graph?.relationships || []).filter(
      (relationship) =>
        filteredTableIds.has(relationship.source_table_id) &&
        filteredTableIds.has(relationship.target_table_id)
    );
  }, [filteredTableIds, graph?.relationships]);

  const baseTablePositions = useMemo(
    () => buildBaseTablePositions(filteredTables, visibleRelationships, layoutMode),
    [filteredTables, layoutMode, visibleRelationships]
  );

  useEffect(() => {
    setManualPositions({});
  }, [layoutMode, graph?.source_label]);

  useEffect(() => {
    if (open && !graph && !loading) {
      onRefresh();
    }
  }, [graph, loading, onRefresh, open]);

  useEffect(() => {
    if (!graph?.tables?.length) {
      setSelectedTableId(null);
      return;
    }
    setSelectedTableId((current) => {
      if (current && graph.tables.some((table) => table.id === current)) {
        return current;
      }
      return graph.tables[0]?.id || null;
    });
  }, [graph]);

  // 数据源切换后重置「选择部分表」/聚焦/视口
  useEffect(() => {
    setPinnedTableIds(null);
    setFocusMode(false);
    setScale(1);
    setPan({ x: CANVAS_PADDING, y: CANVAS_PADDING });
  }, [graph?.source_label]);

  useEffect(() => {
    const handlePointerMove = (event: PointerEvent) => {
      if (dragStateRef.current) {
        const { tableId, startX, startY, originX, originY, dragStartScale } = dragStateRef.current;
        const nextX = Math.max(CANVAS_PADDING, originX + (event.clientX - startX) / dragStartScale);
        const nextY = Math.max(CANVAS_PADDING, originY + (event.clientY - startY) / dragStartScale);
        setManualPositions((prev) => ({
          ...prev,
          [tableId]: { x: nextX, y: nextY },
        }));
        return;
      }
      if (panStateRef.current) {
        const { startX, startY, originX, originY } = panStateRef.current;
        setPan({ x: originX + (event.clientX - startX), y: originY + (event.clientY - startY) });
      }
    };

    const handlePointerUp = () => {
      dragStateRef.current = null;
      panStateRef.current = null;
      setDraggingTableId(null);
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    return () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
    };
  }, []);

  // 滚轮缩放（非 passive 才能 preventDefault）
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const handleWheel = (event: WheelEvent) => {
      event.preventDefault();
      const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12;
      const rect = viewport.getBoundingClientRect();
      const mouseX = event.clientX - rect.left;
      const mouseY = event.clientY - rect.top;
      setScale((prevScale) => {
        const nextScale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, prevScale * factor));
        setPan((prevPan) => {
          const worldX = (mouseX - prevPan.x) / prevScale;
          const worldY = (mouseY - prevPan.y) / prevScale;
          return { x: mouseX - worldX * nextScale, y: mouseY - worldY * nextScale };
        });
        return nextScale;
      });
    };
    viewport.addEventListener("wheel", handleWheel, { passive: false });
    return () => viewport.removeEventListener("wheel", handleWheel);
  }, [open, graph]);

  const tablePositions = useMemo(() => {
    const positions: Record<string, { x: number; y: number }> = { ...baseTablePositions };
    filteredTables.forEach((table) => {
      if (manualPositions[table.id]) {
        positions[table.id] = manualPositions[table.id];
      }
    });
    return positions;
  }, [baseTablePositions, filteredTables, manualPositions]);

  const canvasSize = useMemo(() => {
    const maxX = Math.max(
      CARD_WIDTH + CANVAS_PADDING * 2,
      ...Object.values(tablePositions).map((position) => position.x + CARD_WIDTH + CANVAS_PADDING)
    );
    const maxY = Math.max(
      CARD_HEIGHT + CANVAS_PADDING * 2,
      ...Object.values(tablePositions).map((position) => position.y + CARD_HEIGHT + CANVAS_PADDING)
    );
    return { width: maxX, height: maxY };
  }, [tablePositions]);

  const tableNameMap = useMemo(() => {
    const lookup: Record<string, string> = {};
    allTables.forEach((table) => {
      lookup[table.id] = table.display_name || table.name;
    });
    return lookup;
  }, [allTables]);

  const selectedTable = useMemo(
    () => allTables.find((table) => table.id === selectedTableId) || null,
    [allTables, selectedTableId]
  );

  const isolatedCount = useMemo(() => {
    const degrees = new Map<string, number>();
    (graph?.relationships || []).forEach((relationship) => {
      degrees.set(relationship.source_table_id, (degrees.get(relationship.source_table_id) || 0) + 1);
      degrees.set(relationship.target_table_id, (degrees.get(relationship.target_table_id) || 0) + 1);
    });
    return allTables.filter((table) => (degrees.get(table.id) || 0) === 0).length;
  }, [allTables, graph?.relationships]);

  const selectedTableRelationships = useMemo(() => {
    if (!selectedTableId) return [];
    return (graph?.relationships || []).filter(
      (relationship) =>
        relationship.source_table_id === selectedTableId || relationship.target_table_id === selectedTableId
    );
  }, [graph?.relationships, selectedTableId]);

  const pickerGroups = useMemo(() => {
    const matcher = createSearchMatcher(pickerQuery);
    const filtered = pickerQuery.trim()
      ? allTables.filter((table) => matcher(`${table.display_name || table.name} ${table.business_domain || ""} ${table.schema || ""}`))
      : allTables;
    const grouped = new Map<string, SchemaTable[]>();
    filtered.forEach((table) => {
      const domain = table.business_domain || table.schema || "general";
      const bucket = grouped.get(domain) || [];
      bucket.push(table);
      grouped.set(domain, bucket);
    });
    return Array.from(grouped.entries())
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([domain, tables]) => ({ domain, tables }));
  }, [allTables, pickerQuery]);

  const pickerVisibleTableIds = useMemo(() => {
    const ids = new Set<string>();
    pickerGroups.forEach((group) => group.tables.forEach((table) => ids.add(table.id)));
    return ids;
  }, [pickerGroups]);

  const togglePin = (tableId: string) => {
    setPinnedTableIds((current) => {
      const base = current ?? new Set(allTables.map((table) => table.id));
      const next = new Set(base);
      if (next.has(tableId)) next.delete(tableId);
      else next.add(tableId);
      return next;
    });
  };

  const togglePinAll = () => {
    setPinnedTableIds((current) => {
      const base = current ?? new Set(allTables.map((table) => table.id));
      const next = new Set(base);
      const allSelected = pickerVisibleTableIds.size > 0 && Array.from(pickerVisibleTableIds).every((id) => base.has(id));
      if (allSelected) {
        pickerVisibleTableIds.forEach((id) => next.delete(id));
      } else {
        pickerVisibleTableIds.forEach((id) => next.add(id));
      }
      return next;
    });
  };

  const clearPins = () => setPinnedTableIds(null);

  const resetView = () => {
    setScale(1);
    setPan({ x: CANVAS_PADDING, y: CANVAS_PADDING });
  };

  const zoomBy = (factor: number) => {
    const viewport = viewportRef.current;
    const rect = viewport?.getBoundingClientRect();
    const cx = rect ? rect.width / 2 : 0;
    const cy = rect ? rect.height / 2 : 0;
    setScale((prevScale) => {
      const nextScale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, prevScale * factor));
      setPan((prevPan) => {
        const worldX = (cx - prevPan.x) / prevScale;
        const worldY = (cy - prevPan.y) / prevScale;
        return { x: cx - worldX * nextScale, y: cy - worldY * nextScale };
      });
      return nextScale;
    });
  };

  const totalTableCount = graph?.total_table_count || allTables.length || 0;
  const pinnedCount = pinnedTableIds ? pinnedTableIds.size : totalTableCount;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="dialog-page-like max-w-none w-auto h-auto p-0 overflow-hidden flex flex-col">
        <DialogHeader className="px-6 py-4 border-b bg-white dark:bg-gray-950">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <DialogTitle className="flex items-center gap-2">
                <GitBranch className="h-5 w-5 text-cyan-600" />
                数据脉络
              </DialogTitle>
              <DialogDescription className="mt-1">
                基于外键关系生成可拖拽的数据脉络视图，打开后会自动读取结构，并可切换多种布局方案观察主从关系、连接路径和异常孤岛表。
              </DialogDescription>
            </div>
            <div className="flex w-full justify-center sm:w-[340px] sm:flex-none">
              <Button variant="outline" size="sm" onClick={onRefresh} disabled={loading}>
                {loading ? <RefreshCw className="mr-2 h-3.5 w-3.5 animate-spin" /> : null}
                刷新数据脉络
              </Button>
            </div>
          </div>
        </DialogHeader>

        <div className="grid grid-cols-[1fr_340px] flex-1 min-h-0 bg-slate-50 dark:bg-black">
          <div className="min-w-0 min-h-0 flex flex-col">
            <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-800 bg-white/90 dark:bg-gray-950/90 flex items-center justify-between gap-4 flex-wrap">
              <div className="flex items-center gap-3 text-xs text-gray-600 dark:text-gray-300 flex-wrap">
                <span className="inline-flex items-center gap-1 rounded-full border px-2 py-1 bg-white dark:bg-gray-900">
                  <Database className="h-3.5 w-3.5 text-cyan-600" />
                  {graph?.source_label || "未加载数据库"}
                </span>
                <span>显示 {filteredTables.length} 张</span>
                <span>已选 {pinnedCount}/{totalTableCount}</span>
                <span>关系 {visibleRelationships.length}/{graph?.relationships?.length || 0}</span>
                <span>孤岛 {isolatedCount}</span>
                {graph?.large_graph ? <span className="text-amber-600">大库分层模式</span> : null}
                <span className="text-slate-400">滚轮缩放 · 拖空白平移 · 拖卡片重排</span>
              </div>
              <div className="flex items-center gap-2 flex-wrap justify-end">
                <div className="flex items-center gap-2 rounded-md border border-slate-200 dark:border-slate-800 p-1 bg-white dark:bg-gray-950">
                  {LAYOUT_MODES.map((mode) => (
                    <Button
                      key={mode.id}
                      variant={layoutMode === mode.id ? "default" : "ghost"}
                      size="sm"
                      onClick={() => setLayoutMode(mode.id)}
                      className="h-8 text-xs"
                    >
                      {mode.label}
                    </Button>
                  ))}
                </div>
                <div className="relative">
                  <Button
                    variant={pinnedTableIds === null ? "outline" : "default"}
                    size="sm"
                    onClick={() => setShowTablePicker((value) => !value)}
                  >
                    <ListChecks className="mr-1.5 h-3.5 w-3.5" />
                    选择表
                  </Button>
                  {showTablePicker ? (
                    <div className="absolute right-0 top-full z-30 mt-2 flex max-h-[480px] w-[360px] flex-col overflow-hidden rounded-lg border border-gray-200 bg-white shadow-xl dark:border-gray-800 dark:bg-gray-950">
                      <div className="border-b border-gray-200 p-3 dark:border-gray-800">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-medium text-gray-700 dark:text-gray-200">选择要显示的表</span>
                          <button
                            type="button"
                            onClick={() => setShowTablePicker(false)}
                            className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                        <div className="relative mt-2">
                          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-gray-400" />
                          <Input
                            value={pickerQuery}
                            onChange={(event) => setPickerQuery(event.target.value)}
                            placeholder="搜索表名/业务域"
                            className="h-8 pl-8 text-xs"
                          />
                        </div>
                        <div className="mt-2 flex items-center justify-between text-xs">
                          <button type="button" onClick={togglePinAll} className="text-cyan-600 hover:underline">
                            全选
                          </button>
                          <button type="button" onClick={clearPins} className="text-gray-500 hover:underline">
                            显示全部
                          </button>
                        </div>
                      </div>
                      <div className="flex-1 min-h-0 overflow-auto space-y-3 p-2">
                        {pickerGroups.length === 0 ? (
                          <div className="p-4 text-center text-xs text-gray-400">未找到匹配的表</div>
                        ) : (
                          pickerGroups.map((group) => (
                            <div key={group.domain}>
                              <div className="px-2 py-1 text-[11px] font-medium uppercase tracking-wide text-gray-400">{group.domain}</div>
                              <div className="space-y-0.5">
                                {group.tables.map((table) => {
                                  const checked = pinnedTableIds ? pinnedTableIds.has(table.id) : true;
                                  return (
                                    <button
                                      key={table.id}
                                      type="button"
                                      onClick={() => togglePin(table.id)}
                                      className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs hover:bg-gray-100 dark:hover:bg-gray-800"
                                    >
                                      <span
                                        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                                          checked ? "border-cyan-600 bg-cyan-600" : "border-gray-300 dark:border-gray-600"
                                        }`}
                                      >
                                        {checked ? <Check className="h-3 w-3 text-white" /> : null}
                                      </span>
                                      <span className="truncate">{table.display_name || table.name}</span>
                                      <span className="ml-auto shrink-0 text-[10px] text-gray-400">{table.columns?.length || 0} 字段</span>
                                    </button>
                                  );
                                })}
                              </div>
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  ) : null}
                </div>
                <Button
                  variant={focusMode ? "default" : "outline"}
                  size="sm"
                  onClick={() => setFocusMode((value) => !value)}
                  disabled={!selectedTableId}
                >
                  <Focus className="mr-1.5 h-3.5 w-3.5" />
                  聚焦邻居
                </Button>
                <Button variant="outline" size="sm" onClick={resetView}>
                  <Maximize className="mr-1.5 h-3.5 w-3.5" />
                  适应视图
                </Button>
                <Button variant="outline" size="sm" onClick={() => setManualPositions({})}>
                  重置拖拽
                </Button>
                <div className="relative w-[280px]">
                  <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-gray-400" />
                  <Input
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    placeholder="搜索表名/字段/业务域，支持 /正则/i"
                    className="h-9 pl-8 text-xs bg-white dark:bg-gray-950"
                  />
                </div>
              </div>
            </div>

            {graph?.domain_groups?.length ? (
              <div className="border-b border-gray-200 bg-slate-50 px-5 py-3 dark:border-gray-800 dark:bg-gray-950">
                <div className="mb-2 flex items-center justify-between gap-3 text-xs text-slate-500">
                  <span>业务域概览：按 schema、前缀和表名关键词自动聚合</span>
                  {hiddenFilteredCount > 0 ? <span>另有 {hiddenFilteredCount} 张匹配表未渲染，可继续缩小搜索</span> : null}
                </div>
                <div className="grid grid-cols-2 gap-2 lg:grid-cols-4 xl:grid-cols-6">
                  {graph.domain_groups.slice(0, 12).map((group) => (
                    <button
                      key={group.domain}
                      type="button"
                      onClick={() => setQuery(group.domain)}
                      className="rounded-md border border-slate-200 bg-white p-2 text-left text-xs hover:border-cyan-300 dark:border-slate-800 dark:bg-gray-900 dark:hover:border-cyan-700"
                    >
                      <div className="truncate font-medium text-slate-800 dark:text-slate-100">{group.domain}</div>
                      <div className="mt-1 text-slate-500">表 {group.table_count} · 字段 {group.column_count || 0}</div>
                      <div className="mt-1 text-[10px] text-slate-400">事实 {group.fact_count || 0} / 维度 {group.dimension_count || 0} / 临时 {group.temporary_count || 0}</div>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            <div ref={viewportRef} className="relative flex-1 min-h-0 overflow-hidden">
              {loading ? (
                <div className="h-full flex items-center justify-center text-sm text-gray-500">
                  <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
                  正在读取数据脉络...
                </div>
              ) : !graph ? (
                <div className="h-full flex flex-col items-center justify-center gap-3 text-sm text-gray-500">
                  <GitBranch className="h-8 w-8 text-cyan-500" />
                  <div>正在准备数据脉络，如未自动出现可点击“刷新数据脉络”。</div>
                </div>
              ) : filteredTables.length === 0 ? (
                <div className="h-full flex items-center justify-center text-sm text-gray-500">
                  {pinnedTableIds ? "未选择任何表，请点击「选择表」勾选。" : "未找到匹配的表或字段。"}
                </div>
              ) : (
                <div
                  className="absolute inset-0 overflow-hidden"
                  onPointerDown={(event) => {
                    if (event.button !== 0 && event.button !== 1) return;
                    panStateRef.current = {
                      startX: event.clientX,
                      startY: event.clientY,
                      originX: pan.x,
                      originY: pan.y,
                    };
                  }}
                >
                  <div
                    className="relative rounded-lg border border-cyan-100 dark:border-cyan-950 bg-[radial-gradient(circle_at_1px_1px,rgba(14,165,233,0.18)_1px,transparent_0)] [background-size:22px_22px]"
                    style={{
                      width: canvasSize.width,
                      height: canvasSize.height,
                      transform: `translate(${pan.x}px, ${pan.y}px) scale(${scale})`,
                      transformOrigin: "0 0",
                    }}
                  >
                  <svg className="absolute inset-0 pointer-events-none" width={canvasSize.width} height={canvasSize.height}>
                    <defs>
                      <marker id="schema-arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">
                        <path d="M0,0 L0,6 L9,3 z" fill="#0891b2" />
                      </marker>
                    </defs>
                    {visibleRelationships.map((relationship) => {
                      const sourcePosition = tablePositions[relationship.source_table_id];
                      const targetPosition = tablePositions[relationship.target_table_id];
                      if (!sourcePosition || !targetPosition) {
                        return null;
                      }
                      const sourceX = sourcePosition.x + CARD_WIDTH;
                      const sourceY = sourcePosition.y + CARD_HEIGHT / 2;
                      const targetX = targetPosition.x;
                      const targetY = targetPosition.y + CARD_HEIGHT / 2;
                      const controlOffset = Math.max(80, Math.abs(targetX - sourceX) / 2);
                      const path = `M ${sourceX} ${sourceY} C ${sourceX + controlOffset} ${sourceY}, ${targetX - controlOffset} ${targetY}, ${targetX} ${targetY}`;
                      const highlighted = selectedTableId === relationship.source_table_id || selectedTableId === relationship.target_table_id;
                      return (
                        <path
                          key={relationship.id}
                          d={path}
                          fill="none"
                          stroke={highlighted ? "#f59e0b" : "#0891b2"}
                          strokeWidth={highlighted ? 2.6 : 1.6}
                          strokeOpacity={highlighted ? 0.95 : 0.55}
                          markerEnd="url(#schema-arrow)"
                        />
                      );
                    })}
                  </svg>

                  {filteredTables.map((table) => {
                    const position = tablePositions[table.id];
                    const primaryKeys = (table.columns || []).filter((column) => column.is_pk);
                    const highlighted = selectedTableId === table.id;
                    const dragging = draggingTableId === table.id;
                    const dimmed =
                      selectedTableId !== null &&
                      !highlighted &&
                      neighborIds !== null &&
                      !neighborIds.has(table.id);
                    return (
                      <button
                        key={table.id}
                        type="button"
                        onClick={() => setSelectedTableId((current) => (current === table.id ? null : table.id))}
                        onPointerDown={(event) => {
                          if (event.button !== 0) {
                            return;
                          }
                          event.stopPropagation();
                          dragStateRef.current = {
                            tableId: table.id,
                            startX: event.clientX,
                            startY: event.clientY,
                            originX: position.x,
                            originY: position.y,
                            dragStartScale: scale,
                          };
                          setDraggingTableId(table.id);
                        }}
                        className={`absolute text-left rounded-lg border bg-white dark:bg-gray-950 shadow-sm transition-all overflow-hidden ${
                          highlighted
                            ? "border-amber-400 shadow-amber-200/70 dark:shadow-amber-950/60"
                            : "border-gray-200 dark:border-gray-800 hover:border-cyan-300 dark:hover:border-cyan-800"
                        } ${dragging ? "cursor-grabbing" : "cursor-grab"}`}
                        style={{
                          width: CARD_WIDTH,
                          height: CARD_HEIGHT,
                          left: position.x,
                          top: position.y,
                          touchAction: "none",
                          opacity: dimmed ? 0.35 : 1,
                        }}
                      >
                        <div className="px-3 py-2 border-b border-gray-100 dark:border-gray-800 bg-slate-900 text-white">
                          <div className="flex items-center justify-between gap-2">
                            <div className="text-sm font-medium truncate">{table.display_name || table.name}</div>
                            <Grip className="h-3.5 w-3.5 shrink-0 text-cyan-200/80" />
                          </div>
                          <div className="text-[10px] text-cyan-200 mt-0.5 truncate">
                            {table.business_domain || table.schema || "general"} | {table.table_kind || "table"} | rows: {table.row_count ?? "unknown"}
                          </div>
                        </div>
                        <div className="p-3 space-y-1.5">
                          {(table.columns || []).slice(0, 6).map((column) => (
                            <div key={column.name} className="flex items-center gap-2 text-[11px] text-gray-700 dark:text-gray-300 min-w-0">
                              {column.is_pk ? <KeyRound className="h-3 w-3 text-amber-500 shrink-0" /> : <span className="h-3 w-3 rounded-full border border-cyan-300 shrink-0" />}
                              <span className="font-medium truncate">{column.name}</span>
                              <span className="text-gray-400 truncate">{column.type}</span>
                            </div>
                          ))}
                          {(table.columns || []).length > 6 ? (
                            <div className="text-[10px] text-gray-400 pt-1">+ {(table.columns || []).length - 6} fields</div>
                          ) : null}
                          {primaryKeys.length === 0 ? (
                            <div className="text-[10px] text-amber-600 pt-1">未识别主键</div>
                          ) : null}
                        </div>
                      </button>
                    );
                  })}
                </div>
                <div className="absolute bottom-4 right-4 z-10 flex flex-col gap-1">
                  <Button variant="outline" size="icon" className="h-8 w-8" onClick={() => zoomBy(1.25)} aria-label="放大">
                    <Plus className="h-4 w-4" />
                  </Button>
                  <Button variant="outline" size="icon" className="h-8 w-8" onClick={() => zoomBy(1 / 1.25)} aria-label="缩小">
                    <Minus className="h-4 w-4" />
                  </Button>
                  <Button variant="outline" size="icon" className="h-8 w-8" onClick={resetView} aria-label="适应视图">
                    <Maximize className="h-4 w-4" />
                  </Button>
                </div>
              </div>
              )}
            </div>
          </div>

          <aside className="min-h-0 border-l border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-950 flex flex-col">
            <div className="px-4 py-3 border-b border-gray-200 dark:border-gray-800">
              <div className="flex items-center gap-1 rounded-md border border-gray-200 dark:border-gray-800 p-1">
                <button
                  type="button"
                  onClick={() => setSidePanelTab("relationships")}
                  className={`flex flex-1 items-center justify-center gap-1.5 rounded px-2 py-1.5 text-xs font-medium transition-colors ${
                    sidePanelTab === "relationships" ? "bg-cyan-600 text-white" : "text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
                  }`}
                >
                  <Link2 className="h-3.5 w-3.5" />
                  关系
                </button>
                <button
                  type="button"
                  onClick={() => setSidePanelTab("table")}
                  className={`flex flex-1 items-center justify-center gap-1.5 rounded px-2 py-1.5 text-xs font-medium transition-colors ${
                    sidePanelTab === "table" ? "bg-cyan-600 text-white" : "text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
                  }`}
                >
                  <Table2 className="h-3.5 w-3.5" />
                  表字段
                </button>
              </div>
            </div>
            {sidePanelTab === "relationships" ? (
              <div className="flex-1 min-h-0 overflow-auto p-3 space-y-2">
                {visibleRelationships.length === 0 ? (
                  <div className="text-xs text-gray-500 leading-5">
                    当前范围内没有检测到外键关系。可检查数据库是否声明了外键，或在 SQL/数据字典中补充关系约束。
                  </div>
                ) : (
                  visibleRelationships.map((relationship) => (
                    <button
                      key={relationship.id}
                      type="button"
                      onClick={() => setSelectedTableId(relationship.source_table_id)}
                      className="w-full text-left rounded-md border border-gray-200 dark:border-gray-800 p-3 hover:border-cyan-300 dark:hover:border-cyan-800"
                    >
                      <div className="text-xs font-medium text-gray-800 dark:text-gray-100 truncate">{relationship.name}</div>
                      <div className="text-[11px] text-gray-500 dark:text-gray-400 mt-1 leading-5 break-words">
                        <span>{tableNameMap[relationship.source_table_id] || relationship.source_table_id}</span>
                        <span> ({relationship.source_columns.join(", ") || "-"})</span>
                        <span> -&gt; </span>
                        <span>{tableNameMap[relationship.target_table_id] || relationship.target_table_id}</span>
                        <span> ({relationship.target_columns.join(", ") || "-"})</span>
                      </div>
                    </button>
                  ))
                )}
              </div>
            ) : (
              <div className="flex-1 min-h-0 overflow-auto p-3">
                {!selectedTable ? (
                  <div className="text-xs text-gray-500 leading-5">点击画布中的表节点，查看该表的完整字段与键信息。</div>
                ) : (
                  <div className="space-y-3">
                    <div>
                      <div className="flex items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100">
                        <Table2 className="h-4 w-4 text-cyan-600" />
                        {selectedTable.display_name || selectedTable.name}
                      </div>
                      <div className="mt-1 text-[11px] text-gray-500 break-words">
                        {[selectedTable.schema, selectedTable.business_domain, selectedTable.table_kind].filter(Boolean).join(" · ") || "未分类"}
                      </div>
                      <div className="mt-0.5 text-[11px] text-gray-500">
                        行数 {selectedTable.row_count ?? "unknown"} · 字段 {selectedTable.columns?.length || 0}
                      </div>
                    </div>
                    <div className="space-y-1">
                      {(selectedTable.columns || []).map((column) => (
                        <div key={column.name} className="rounded-md border border-gray-100 dark:border-gray-800 px-2.5 py-2">
                          <div className="flex items-center gap-1.5 text-xs text-gray-800 dark:text-gray-100">
                            {column.is_pk ? <KeyRound className="h-3 w-3 text-amber-500 shrink-0" /> : null}
                            <span className="font-medium truncate">{column.name}</span>
                            <span className="text-gray-400 truncate">{column.type}</span>
                            {column.is_partition ? <span className="ml-auto shrink-0 rounded border border-violet-300 px-1 text-[10px] text-violet-600">分区</span> : null}
                            {column.nullable === false ? (
                              <span className="shrink-0 text-[10px] text-gray-400">非空</span>
                            ) : (
                              <span className="shrink-0 text-[10px] text-gray-400">可空</span>
                            )}
                          </div>
                          {column.definition ? <div className="mt-1 text-[11px] leading-4 text-gray-500 break-words">{column.definition}</div> : null}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </aside>
        </div>
      </DialogContent>
    </Dialog>
  );
}
