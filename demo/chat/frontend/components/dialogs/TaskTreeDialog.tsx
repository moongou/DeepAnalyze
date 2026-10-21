"use client";

import { memo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { ListTree, Plus, ArrowUp, ArrowDown, ArrowLeft, ArrowRight } from "lucide-react";

import { type TaskTreeNode } from "@/lib/task-tree";
export { parseTaskTreeContent, type TaskTreeNode } from "@/lib/task-tree";

// 顶层（根级）添加任务使用的特殊键，非真实节点 id
const ROOT_ADD_KEY = "__root__";

// 添加任务表单：多行输入，每行一个任务名，可一次添加多个
function AddTaskForm({
  isEnglish,
  onSubmit,
  onCancel,
}: {
  isEnglish: boolean;
  onSubmit: (names: string[]) => void;
  onCancel: () => void;
}) {
  const [text, setText] = useState("");
  const names = text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

  return (
    <div className="mb-1 rounded-md border border-dashed border-amber-400 bg-amber-50/60 p-2 dark:border-amber-500/50 dark:bg-amber-900/10">
      <Textarea
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={
          isEnglish
            ? "One task per line, e.g.\nClean missing values\nBuild regression model"
            : "每行输入一个任务名，可一次添加多个，例如：\n清洗缺失值\n建立回归模型"
        }
        className="min-h-[72px] text-sm"
      />
      <div className="mt-2 flex items-center gap-2">
        <Button
          size="sm"
          disabled={names.length === 0}
          onClick={() => onSubmit(names)}
          className="h-7 text-xs bg-amber-600 hover:bg-amber-700 text-white disabled:opacity-50"
        >
          {isEnglish
            ? `Add ${names.length} task${names.length > 1 ? "s" : ""}`
            : `添加 ${names.length} 个任务`}
        </Button>
        <Button size="sm" variant="outline" onClick={onCancel} className="h-7 text-xs">
          {isEnglish ? "Cancel" : "取消"}
        </Button>
      </div>
    </div>
  );
}

// TaskTree 任务节点组件
export const TaskTreeItem = memo(function TaskTreeItem({
  node,
  selectedTasks,
  toggleTask,
  depth,
  addingToId,
  onStartAdd,
  onSubmitAdd,
  onCancelAdd,
  isEnglish,
  onMoveTask,
  onPromoteTask,
  onDemoteTask,
}: {
  node: TaskTreeNode;
  selectedTasks: Set<string>;
  toggleTask: (id: string, node: TaskTreeNode) => void;
  depth: number;
  addingToId: string | null;
  onStartAdd: (id: string) => void;
  onSubmitAdd: (names: string[]) => void;
  onCancelAdd: () => void;
  isEnglish: boolean;
  onMoveTask: (taskId: string, direction: "up" | "down") => void;
  onPromoteTask: (taskId: string) => void;
  onDemoteTask: (taskId: string) => void;
}) {
  const isChecked = selectedTasks.has(node.id);
  const hasChildren = node.children && node.children.length > 0;
  const allChildrenChecked = hasChildren && node.children!.every((c) => selectedTasks.has(c.id));
  const isAdding = addingToId === node.id;

  const reorderBtnClass =
    "h-6 w-6 p-0 shrink-0 text-gray-400 hover:text-amber-600 hover:bg-amber-50 dark:hover:bg-amber-900/20";

  return (
    <div>
      <div className="group flex items-center gap-2 py-1.5 hover:bg-gray-50 dark:hover:bg-gray-900 rounded px-2">
        <Checkbox
          checked={hasChildren ? allChildrenChecked : isChecked}
          onCheckedChange={() => toggleTask(node.id, node)}
          className="border-2 border-gray-400 dark:border-gray-500 data-[state=checked]:border-amber-600 dark:data-[state=checked]:border-amber-600 data-[state=checked]:bg-amber-600 dark:data-[state=checked]:bg-amber-600"
        />
        <div className="flex-1 min-w-0">
          <div className="text-sm font-medium text-gray-800 dark:text-gray-200">
            <span className="text-amber-600 dark:text-amber-400 mr-1 font-mono">[{node.id}]</span>
            {node.name}
          </div>
          {node.description && (
            <div className="text-xs text-gray-500 dark:text-gray-400 mt-0.5 whitespace-pre-wrap">{node.description}</div>
          )}
          {node.requirements?.length ? <details className="mt-1 text-xs text-muted-foreground">
            <summary className="cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">{isEnglish ? 'Acceptance requirements' : '验收条件'}（{node.requirements.length}）</summary>
            <ul className="mt-1 list-disc space-y-1 pl-4 leading-5">{node.requirements.map(requirement =>
              <li key={requirement.id}>{requirement.description}{requirement.artifact_suffix ? ` · ${requirement.artifact_suffix}` : ''}{requirement.columns?.length ? ` · ${requirement.columns.join('、')}` : ''}{requirement.min_rows !== undefined ? ` · ${requirement.allow_empty ? '非空时' : ''}至少 ${requirement.min_rows} 行` : ''}{requirement.allow_empty === true ? (isEnglish ? ' · Empty results allowed' : ' · 允许空结果') : ''}</li>
            )}</ul>
          </details> : null}
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onMoveTask(node.id, "up")}
          title={isEnglish ? "Move up (same level)" : "上移（同级顺序）"}
          className={reorderBtnClass}
        >
          <ArrowUp className="size-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onMoveTask(node.id, "down")}
          title={isEnglish ? "Move down (same level)" : "下移（同级顺序）"}
          className={reorderBtnClass}
        >
          <ArrowDown className="size-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onPromoteTask(node.id)}
          title={isEnglish ? "Promote one level up" : "升级（提升一层）"}
          className={reorderBtnClass}
        >
          <ArrowLeft className="size-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onDemoteTask(node.id)}
          title={isEnglish ? "Demote under previous sibling" : "降级（并入上一任务）"}
          className={reorderBtnClass}
        >
          <ArrowRight className="size-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onStartAdd(node.id)}
          title={isEnglish ? "Add subtask" : "添加子任务"}
          className={reorderBtnClass}
        >
          <Plus className="size-3.5" />
        </Button>
      </div>
      {isAdding && (
        <div className="pl-5">
          <AddTaskForm isEnglish={isEnglish} onSubmit={onSubmitAdd} onCancel={onCancelAdd} />
        </div>
      )}
      {hasChildren && (
        <div className="pl-5">
          {node.children!.map((child) => (
            <TaskTreeItem
              key={child.id}
              node={child}
              selectedTasks={selectedTasks}
              toggleTask={toggleTask}
              depth={depth + 1}
              addingToId={addingToId}
              onStartAdd={onStartAdd}
              onSubmitAdd={onSubmitAdd}
              onCancelAdd={onCancelAdd}
              isEnglish={isEnglish}
              onMoveTask={onMoveTask}
              onPromoteTask={onPromoteTask}
              onDemoteTask={onDemoteTask}
            />
          ))}
        </div>
      )}
    </div>
  );
});

interface TaskTreeDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  taskTreeData: TaskTreeNode[] | null;
  language?: "zh-CN" | "en";
  selectedTasks: Set<string>;
  toggleTask: (id: string, node: TaskTreeNode) => void;
  selectAllTasks: () => void;
  deselectAllTasks: () => void;
  onAddTasks: (parentId: string | null, names: string[]) => void;
  onMoveTask: (taskId: string, direction: "up" | "down") => void;
  onPromoteTask: (taskId: string) => void;
  onDemoteTask: (taskId: string) => void;
  onConfirm: () => void;
}

export function TaskTreeDialog({
  open, onOpenChange, taskTreeData, language = "zh-CN", selectedTasks, toggleTask,
  selectAllTasks, deselectAllTasks, onAddTasks, onMoveTask, onPromoteTask, onDemoteTask, onConfirm,
}: TaskTreeDialogProps) {
  const isEnglish = language === "en";
  const [addingToId, setAddingToId] = useState<string | null>(null);

  const startAdd = (id: string) => setAddingToId(id);
  const cancelAdd = () => setAddingToId(null);
  const submitAdd = (names: string[]) => {
    onAddTasks(addingToId === ROOT_ADD_KEY ? null : addingToId, names);
    setAddingToId(null);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) setAddingToId(null);
        onOpenChange(o);
      }}
    >
      <DialogContent className="sm:max-w-[600px]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ListTree className="h-5 w-5 text-amber-600" />
            {isEnglish ? "Select Analysis Tasks" : "选择分析任务"}
          </DialogTitle>
          <DialogDescription>
            {isEnglish
              ? "Choose the tasks you want the agent to execute. Add your own tasks, and use the arrow buttons to reorder tasks (↑↓), promote (←) or demote (→) them across levels — the agent will follow this order and hierarchy."
              : "请选择您希望智能体执行的分析任务，也可在任何任务下新增任务。使用箭头调整任务：↑↓ 同级上移/下移，← 升级一层，→ 并入上一任务（降级）。智能体将按此顺序与层级执行分析。"}
          </DialogDescription>
        </DialogHeader>

        <div className="flex items-center gap-2 py-2 border-b border-gray-100 dark:border-gray-800">
          <Button variant="outline" size="sm" onClick={selectAllTasks} className="text-xs h-7">
            {isEnglish ? "Select all" : "全选"}
          </Button>
          <Button variant="outline" size="sm" onClick={deselectAllTasks} className="text-xs h-7">
            {isEnglish ? "Clear all" : "取消全选"}
          </Button>
          <span className="ml-auto text-xs text-gray-500 dark:text-gray-400">
            {isEnglish ? `Selected ${selectedTasks.size}` : `已选 ${selectedTasks.size} 项`}
          </span>
        </div>

        <div className="py-2 overflow-y-auto max-h-[50vh]">
          {/* 顶层（根级）添加任务入口 */}
          {addingToId === ROOT_ADD_KEY ? (
            <AddTaskForm isEnglish={isEnglish} onSubmit={submitAdd} onCancel={cancelAdd} />
          ) : (
            <button
              type="button"
              onClick={() => setAddingToId(ROOT_ADD_KEY)}
              className="mb-1 flex w-full items-center justify-center gap-1 rounded-md border border-dashed border-gray-300 py-1.5 text-xs text-gray-500 hover:border-amber-400 hover:text-amber-600 dark:border-gray-700 dark:text-gray-400 dark:hover:border-amber-500 dark:hover:text-amber-400"
            >
              <Plus className="size-3.5" />
              {isEnglish ? "Add top-level task" : "添加顶层任务"}
            </button>
          )}

          {taskTreeData?.map((node) => (
            <TaskTreeItem
              key={node.id}
              node={node}
              selectedTasks={selectedTasks}
              toggleTask={toggleTask}
              depth={0}
              addingToId={addingToId}
              onStartAdd={startAdd}
              onSubmitAdd={submitAdd}
              onCancelAdd={cancelAdd}
              isEnglish={isEnglish}
              onMoveTask={onMoveTask}
              onPromoteTask={onPromoteTask}
              onDemoteTask={onDemoteTask}
            />
          ))}
        </div>

        <DialogFooter className="gap-2 sm:gap-0">
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {isEnglish ? "Cancel" : "取消"}
          </Button>
          <Button
            onClick={onConfirm}
            disabled={selectedTasks.size === 0}
            className="bg-amber-600 hover:bg-amber-700 text-white disabled:opacity-50"
          >
            {isEnglish ? "Confirm" : "确认选择"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
