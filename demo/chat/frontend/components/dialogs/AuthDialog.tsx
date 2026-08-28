"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";

interface AuthDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  isLoggedIn: boolean;
  isLoginMode: boolean;
  authUsername: string;
  setAuthUsername: (v: string) => void;
  authPassword: string;
  setAuthPassword: (v: string) => void;
  registeredUsers: string[];
  onAuth: () => void;
  onToggleMode: () => void;
}

export function AuthDialog({
  open, onOpenChange, isLoggedIn, isLoginMode,
  authUsername, setAuthUsername, authPassword, setAuthPassword,
  registeredUsers: _registeredUsers, onAuth, onToggleMode,
}: AuthDialogProps) {
  return (
    <Dialog open={open} onOpenChange={(open) => {
      if (!isLoggedIn && !open) return; // Prevent closing when not logged in
      onOpenChange(open);
    }}>
      <DialogContent className="sm:max-w-[450px]">
        <DialogHeader>
          <div className="flex flex-col items-center mb-4">
            <DialogTitle className="text-xl font-bold">雨途欢迎您一起前行</DialogTitle>
            <DialogDescription className="sr-only">
              登录或注册用户账号后进入智能分析工作台。
            </DialogDescription>
          </div>
        </DialogHeader>
        <div className="space-y-4 py-4">
          <div className="space-y-2">
            <label className="text-sm font-medium">用户名</label>
            <Input
              value={authUsername}
              onChange={(e) => setAuthUsername(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") onAuth(); }}
              placeholder="请输入用户名"
            />
          </div>
          <div className="space-y-2">
            <label className="text-sm font-medium">密码</label>
            <Input
              type="password"
              value={authPassword}
              onChange={(e) => setAuthPassword(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") onAuth(); }}
              placeholder={isLoginMode ? "请输入密码（可为空）" : "最少 8 位密码"}
            />
            {isLoginMode ? (
              <div className="text-xs leading-5 text-slate-500 dark:text-slate-400">
                超级管理员 rfg 可直接留空密码登录。
              </div>
            ) : null}
          </div>
          <Button className="w-full" onClick={onAuth}>
            {isLoginMode ? "登录" : "注册"}
          </Button>
          <div className="text-center text-xs text-gray-500">
            {isLoginMode ? "没有账号？" : "已有账号？"}
            <button
              className="text-blue-600 hover:underline ml-1"
              onClick={onToggleMode}
            >
              {isLoginMode ? "立即注册" : "去登录"}
            </button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
