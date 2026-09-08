"use client";

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";

export function AboutDialog({ open, onOpenChange }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const updatedAt = process.env.NEXT_PUBLIC_APP_UPDATED_AT;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>关于 DeepAnalyze</DialogTitle>
          <DialogDescription>智能数据分析与风险研判系统</DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
          <dt className="text-muted-foreground">全面改造</dt>
          <dd>moongou</dd>
          <dt className="text-muted-foreground">系统版本</dt>
          <dd>v{process.env.NEXT_PUBLIC_APP_VERSION}</dd>
          <dt className="text-muted-foreground">最后更新日期</dt>
          <dd><time dateTime={updatedAt}>{updatedAt}</time></dd>
        </dl>
        <div className="border-t pt-4 text-xs leading-6 text-muted-foreground">
          <p>© {updatedAt?.slice(0, 4)} moongou</p>
          <p>本系统由 moongou 开发与维护。原有开源项目及第三方组件的版权与许可声明予以保留。</p>
        </div>
      </DialogContent>
    </Dialog>
  );
}
