"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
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
import { Download, Loader2, Trash2 } from "lucide-react";

interface ProjectItem {
  id: number;
  name: string;
  created_at: string;
  storage_size?: string;
}

interface ProjectManagerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  userProjects: ProjectItem[];
  onLoad: (id: number) => void;
  onDelete: (id: number) => void;
  onExport: (id: number, exportName: string) => void;
  exportingProjectId?: number | null;
}

export function ProjectManagerDialog({
  open, onOpenChange, userProjects, onLoad, onDelete, onExport, exportingProjectId,
}: ProjectManagerDialogProps) {
  const [exportTarget, setExportTarget] = useState<ProjectItem | null>(null);
  const [exportName, setExportName] = useState("");

  useEffect(() => {
    if (exportTarget) {
      setExportName(exportTarget.name);
    }
  }, [exportTarget]);

  const closeExportDialog = () => {
    setExportTarget(null);
    setExportName("");
  };

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="sm:max-w-[600px] max-h-[80vh] flex flex-col">
          <DialogHeader>
            <DialogTitle>项目中心</DialogTitle>
            <DialogDescription>
              浏览、打开、导出或删除当前账号已保存的项目快照。导出的 .da-project.zip 将作为后续导入的标准包格式。
            </DialogDescription>
          </DialogHeader>
          <div className="flex-1 overflow-y-auto py-4">
            {userProjects.length === 0 ? (
              <div className="text-center py-10 text-gray-500 italic text-sm">
                暂无保存的项目快照
              </div>
            ) : (
              <div className="space-y-3">
                {userProjects.map((proj) => {
                  const isExporting = exportingProjectId === proj.id;
                  return (
                    <div
                      key={proj.id}
                      className="flex items-center justify-between p-3 border border-gray-200 dark:border-gray-800 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-900 transition-colors"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium truncate">{proj.name}</div>
                        <div className="text-[10px] text-gray-500 mt-1">
                          保存时间：{new Date(proj.created_at).toLocaleString()}
                          {proj.storage_size && (
                            <span className="ml-2 px-1.5 py-0.5 bg-gray-100 dark:bg-gray-800 rounded text-[9px] font-mono">
                              {proj.storage_size}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-2 ml-4">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-8 px-3 text-xs"
                          onClick={() => onLoad(proj.id)}
                        >
                          打开
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-8 px-3 text-xs border-cyan-200 text-cyan-700 hover:bg-cyan-50 dark:border-cyan-900 dark:text-cyan-300"
                          onClick={() => setExportTarget(proj)}
                          disabled={isExporting}
                        >
                          {isExporting ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Download className="mr-1.5 h-3.5 w-3.5" />}
                          导出项目
                        </Button>
                        <AlertDialog>
                          <AlertDialogTrigger asChild>
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-8 w-8 p-0 text-red-500 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20"
                            >
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </AlertDialogTrigger>
                          <AlertDialogContent>
                            <AlertDialogHeader>
                              <AlertDialogTitle>确认删除项目？</AlertDialogTitle>
                              <AlertDialogDescription>
                                这将永久删除项目记录及其相关的工作空间文件。
                              </AlertDialogDescription>
                            </AlertDialogHeader>
                            <AlertDialogFooter>
                              <AlertDialogCancel>取消</AlertDialogCancel>
                              <AlertDialogAction
                                className="bg-red-600 hover:bg-red-700"
                                onClick={() => onDelete(proj.id)}
                              >
                                确认删除
                              </AlertDialogAction>
                            </AlertDialogFooter>
                          </AlertDialogContent>
                        </AlertDialog>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(exportTarget)} onOpenChange={(nextOpen) => { if (!nextOpen) closeExportDialog(); }}>
        <DialogContent className="sm:max-w-[420px]">
          <DialogHeader>
            <DialogTitle>导出项目</DialogTitle>
            <DialogDescription>
              设置导出名称后，将当前项目快照打包为本地文件。文件后缀固定为 .da-project.zip。
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-2">
              <label className="text-sm font-medium">导出名称</label>
              <Input
                value={exportName}
                onChange={(event) => setExportName(event.target.value)}
                placeholder="请输入导出名称"
              />
            </div>
            <div className="rounded-md border border-cyan-200 bg-cyan-50/80 px-3 py-2 text-[11px] leading-5 text-cyan-900 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-100">
              导出包会包含项目元数据、聊天记录、侧边指导与完整工作区文件，后续版本可直接用于导入恢复。
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={closeExportDialog}>取消</Button>
              <Button
                onClick={() => {
                  if (!exportTarget) return;
                  onExport(exportTarget.id, exportName.trim() || exportTarget.name);
                  closeExportDialog();
                }}
                disabled={!exportTarget || exportingProjectId === exportTarget.id}
              >
                {exportingProjectId === exportTarget?.id ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Download className="mr-2 h-4 w-4" />}
                开始导出
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
