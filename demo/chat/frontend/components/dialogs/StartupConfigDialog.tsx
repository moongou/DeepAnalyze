"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { AlertCircle, Cpu, Zap } from "lucide-react";

export interface StartupConfig {
  executionMode: "auto" | "cpu_only";
}

interface StartupConfigDialogProps {
  open: boolean;
  onConfirm: (config: StartupConfig) => void;
}

export function StartupConfigDialog({ open, onConfirm }: StartupConfigDialogProps) {
  const [selectedMode, setSelectedMode] = useState<"auto" | "cpu_only">("auto");

  const handleConfirm = () => {
    onConfirm({ executionMode: selectedMode });
  };

  return (
    <Dialog open={open} onOpenChange={() => {}}>
      <DialogContent className="max-w-md" onPointerDownOutside={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>启动配置</DialogTitle>
          <DialogDescription>
            请选择执行模式。此选择将影响可用的模型配置选项。
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-4">
          <RadioGroup value={selectedMode} onValueChange={(v) => setSelectedMode(v as "auto" | "cpu_only")}>
            {/* Auto Mode */}
            <div className="flex items-start space-x-3 p-4 border border-gray-200 rounded-lg hover:bg-gray-50 cursor-pointer transition">
              <RadioGroupItem value="auto" id="mode-auto" className="mt-1" />
              <div className="flex-1">
                <Label htmlFor="mode-auto" className="font-semibold cursor-pointer flex items-center gap-2">
                  <Zap className="w-4 h-4 text-blue-500" />
                  自动选择 (推荐)
                </Label>
                <p className="text-sm text-gray-600 mt-1 ml-6">
                  系统自动检测并使用可用的最优模型（本地 vLLM 或远程 API）
                </p>
                <ul className="text-xs text-gray-500 mt-2 ml-6 space-y-1">
                  <li>✓ 支持本地 vLLM 模型</li>
                  <li>✓ 支持远程 API 模型</li>
                  <li>✓ 自动模型切换</li>
                </ul>
              </div>
            </div>

            {/* CPU Only Mode */}
            <div className="flex items-start space-x-3 p-4 border border-gray-200 rounded-lg hover:bg-gray-50 cursor-pointer transition">
              <RadioGroupItem value="cpu_only" id="mode-cpu-only" className="mt-1" />
              <div className="flex-1">
                <Label htmlFor="mode-cpu-only" className="font-semibold cursor-pointer flex items-center gap-2">
                  <Cpu className="w-4 h-4 text-orange-500" />
                  仅 CPU 模式
                </Label>
                <p className="text-sm text-gray-600 mt-1 ml-6">
                  仅使用远程 API 模型，不启用本地 vLLM。必须配置有效模型才能开始工作。
                </p>
                <div className="bg-orange-50 border border-orange-200 rounded p-2 mt-2 ml-6 flex gap-2">
                  <AlertCircle className="w-4 h-4 text-orange-600 flex-shrink-0 mt-0.5" />
                  <p className="text-xs text-orange-700">
                    此模式下必须在"系统设置"中配置远程模型才能使用。
                  </p>
                </div>
              </div>
            </div>
          </RadioGroup>
        </div>

        <DialogFooter>
          <Button onClick={handleConfirm} className="w-full">
            确认
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
