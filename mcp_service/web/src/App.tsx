import type { ReactNode } from "react";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BookOpen,
  Cpu,
  Database,
  History,
  KeyRound,
  LogOut,
  Moon,
  Settings,
  Sun,
  Terminal,
} from "lucide-react";
import { api } from "./lib/api";
import { Button } from "./components/ui";
import { AuthView } from "./views/AuthView";
import { OverviewView } from "./views/OverviewView";
import { ModelsView } from "./views/ModelsView";
import { SourcesView } from "./views/SourcesView";
import { KnowledgeView } from "./views/KnowledgeView";
import { TokensView } from "./views/TokensView";
import { ConsoleView } from "./views/ConsoleView";
import { RunsView } from "./views/RunsView";
import { SettingsView } from "./views/SettingsView";

type TabKey = "overview" | "models" | "sources" | "knowledge" | "tokens" | "console" | "runs" | "settings";

const NAV_ITEMS: { key: TabKey; label: string; icon: ReactNode }[] = [
  { key: "overview", label: "概览与接入", icon: <Activity className="h-4 w-4" /> },
  { key: "models", label: "大模型", icon: <Cpu className="h-4 w-4" /> },
  { key: "sources", label: "数据源", icon: <Database className="h-4 w-4" /> },
  { key: "knowledge", label: "业务知识", icon: <BookOpen className="h-4 w-4" /> },
  { key: "tokens", label: "访问令牌", icon: <KeyRound className="h-4 w-4" /> },
  { key: "console", label: "MCP 测试台", icon: <Terminal className="h-4 w-4" /> },
  { key: "runs", label: "运行记录", icon: <History className="h-4 w-4" /> },
  { key: "settings", label: "服务设置", icon: <Settings className="h-4 w-4" /> },
];

const VALID_TABS = new Set<string>(NAV_ITEMS.map((item) => item.key));

function readHashTab(): TabKey {
  const raw = window.location.hash.replace(/^#\/?/, "").split(/[?#]/)[0];
  return VALID_TABS.has(raw) ? (raw as TabKey) : "overview";
}

function readTheme(): boolean {
  try {
    const saved = localStorage.getItem("da-mcp-theme");
    if (saved) return saved === "dark";
  } catch {
    /* 忽略 */
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function App() {
  const [booting, setBooting] = useState(true);
  const [configured, setConfigured] = useState(true);
  const [version, setVersion] = useState("");
  const [authenticated, setAuthenticated] = useState(false);

  const [tab, setTab] = useState<TabKey>(readHashTab);
  const [dark, setDark] = useState<boolean>(readTheme);
  const [consolePresetToken, setConsolePresetToken] = useState("");
  const [focusRunId, setFocusRunId] = useState("");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  const checkAuth = useCallback(async () => {
    setBooting(true);
    try {
      const state = await api.get<{ configured: boolean; version: string }>("/state");
      setConfigured(state.configured);
      setVersion(state.version);
      if (state.configured) {
        try {
          await api.get("/session");
          setAuthenticated(true);
        } catch {
          setAuthenticated(false);
        }
      } else {
        setAuthenticated(false);
      }
    } catch {
      setAuthenticated(false);
    } finally {
      setBooting(false);
    }
  }, []);

  useEffect(() => {
    void checkAuth();
  }, [checkAuth]);

  useEffect(() => {
    const onUnauthorized = () => setAuthenticated(false);
    const onHashChange = () => setTab(readHashTab());
    window.addEventListener("da-mcp:unauthorized", onUnauthorized);
    window.addEventListener("hashchange", onHashChange);
    return () => {
      window.removeEventListener("da-mcp:unauthorized", onUnauthorized);
      window.removeEventListener("hashchange", onHashChange);
    };
  }, []);

  function navigate(next: string) {
    if (!VALID_TABS.has(next)) return;
    window.location.hash = `#/${next}`;
    setTab(next as TabKey);
  }

  function toggleTheme() {
    const next = !dark;
    setDark(next);
    try {
      localStorage.setItem("da-mcp-theme", next ? "dark" : "light");
    } catch {
      /* 忽略 */
    }
  }

  async function handleLogout() {
    try {
      await api.post("/logout");
    } catch {
      /* 忽略 */
    }
    setAuthenticated(false);
  }

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center text-xs text-muted-foreground">
        正在连接管理服务…
      </div>
    );
  }

  if (!authenticated) {
    return (
      <AuthView
        configured={configured}
        version={version}
        onAuthenticated={() => {
          setConfigured(true);
          setAuthenticated(true);
        }}
      />
    );
  }

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-background text-foreground">
      <aside className="w-full md:w-56 shrink-0 border-b md:border-b-0 md:border-r bg-card/40 flex flex-col">
        <div className="flex items-center justify-between px-4 py-3.5 border-b">
          <div>
            <div className="text-sm font-semibold tracking-tight">DeepAnalyze MCP</div>
            <div className="text-[11px] text-muted-foreground font-mono">{version}</div>
          </div>
          <Button size="sm" variant="ghost" onClick={toggleTheme} title={dark ? "切换浅色" : "切换深色"}>
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
        </div>

        <nav className="flex md:flex-col gap-1 p-2 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const active = tab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => navigate(item.key)}
                className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  active
                    ? "bg-primary text-primary-foreground"
                    : "text-foreground hover:bg-secondary"
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="mt-auto hidden md:block p-2 border-t">
          <Button size="sm" variant="ghost" className="w-full justify-start" onClick={() => void handleLogout()}>
            <LogOut className="h-4 w-4" />
            退出登录
          </Button>
        </div>
      </aside>

      <main className="flex-1 min-w-0 overflow-y-auto p-4 sm:p-6">
        <div className="mx-auto max-w-6xl">
          {tab === "overview" ? <OverviewView onNavigate={navigate} /> : null}
          {tab === "models" ? <ModelsView /> : null}
          {tab === "sources" ? <SourcesView /> : null}
          {tab === "knowledge" ? <KnowledgeView /> : null}
          {tab === "tokens" ? (
            <TokensView
              onUseInConsole={(token) => {
                setConsolePresetToken(token);
                navigate("console");
              }}
            />
          ) : null}
          {tab === "console" ? (
            <ConsoleView
              presetToken={consolePresetToken}
              onConsumePresetToken={() => setConsolePresetToken("")}
              onOpenRun={(runId) => {
                setFocusRunId(runId);
                navigate("runs");
              }}
            />
          ) : null}
          {tab === "runs" ? (
            <RunsView initialRunId={focusRunId} onClearInitial={() => setFocusRunId("")} />
          ) : null}
          {tab === "settings" ? <SettingsView /> : null}
        </div>
      </main>
    </div>
  );
}
