"use client";

import { useMemo, useState } from "react";
import {
  MarketplaceSettingsPanel,
  type MarketplaceCatalog,
  type MarketplaceInstallOptions,
  type MarketplaceItem,
  type MarketplaceItemType,
  type MarketplaceSkillDraft,
} from "@/components/dialogs/MarketplaceSettingsPanel";

const TOOL_ITEM: MarketplaceItem = {
  id: "e2e-tool",
  item_type: "tool",
  name: "E2E Tool",
  publisher: "qa",
  version: "1.0.0",
  summary: "Tool smoke entry",
  description: "Tool smoke entry",
  category: "Test",
  rating: 5,
  downloads: 1,
  tags: ["e2e"],
  download_url: "https://example.com/tool",
  docs_url: "https://example.com/tool/docs",
  homepage_url: "https://example.com/tool",
  install_hint: "",
  methodology: "",
  installed_by_default: false,
  install_status: "available",
  is_installed: false,
  enabled: false,
  installed_at: null,
  updated_at: null,
  notes: "",
  integration_status: "not_ready",
};

const SKILL_ITEM: MarketplaceItem = {
  id: "e2e-http-skill",
  item_type: "skill",
  name: "E2E HTTP Skill",
  publisher: "qa",
  version: "1.0.0",
  summary: "Skill install form test entry",
  description: "Skill install form test entry",
  category: "E2E",
  rating: 5,
  downloads: 1,
  tags: ["e2e", "external"],
  download_url: "https://example.com/skill",
  docs_url: "https://example.com/skill/docs",
  homepage_url: "https://example.com/skill",
  install_hint: "",
  methodology: "",
  installed_by_default: false,
  install_status: "available",
  is_installed: false,
  enabled: false,
  installed_at: null,
  updated_at: null,
  notes: "",
  integration_status: "partial",
  runtime: "workflow",
  entrypoint: "builtin:external_skill_reference",
  permissions: ["data.read", "shell.exec"],
  config_schema: {},
  install_config: {},
  install_permission_scopes: {},
  api_state: {},
};

const INITIAL_CATALOG: MarketplaceCatalog = {
  tools: [TOOL_ITEM],
  skills: [SKILL_ITEM],
  installed: [],
  installed_groups: [
    { key: "tool", label: "Tool Market (0)", count: 0, items: [] },
    { key: "skill", label: "Skill Market (0)", count: 0, items: [] },
  ],
  categories: {
    tool: ["Test"],
    skill: ["E2E"],
  },
  summary: {
    tool_count: 1,
    skill_count: 1,
    installed_count: 0,
    enabled_count: 0,
    ready_count: 0,
    partial_count: 0,
  },
};

export default function MarketplaceInstallFormE2EPage() {
  const [catalog] = useState<MarketplaceCatalog>(INITIAL_CATALOG);
  const [lastInstallPayload, setLastInstallPayload] = useState<Record<string, unknown> | null>(null);
  const [registerPayload, setRegisterPayload] = useState<MarketplaceSkillDraft | null>(null);

  const responsePayload = useMemo(() => {
    return {
      install: lastInstallPayload,
      register: registerPayload,
    };
  }, [lastInstallPayload, registerPayload]);

  const handleInstall = (itemType: MarketplaceItemType, itemId: string, options?: MarketplaceInstallOptions) => {
    setLastInstallPayload({
      itemType,
      itemId,
      options: options || {},
    });
  };

  const handleRegister = (draft: MarketplaceSkillDraft) => {
    setRegisterPayload(draft);
  };

  return (
    <main className="mx-auto max-w-6xl space-y-4 px-4 py-6">
      <h1 className="text-xl font-semibold">Marketplace Install Form E2E Harness</h1>
      <p className="text-sm text-slate-600">仅用于自动化验证 external_executor 与 permission_scopes 表单行为。</p>

      <MarketplaceSettingsPanel
        catalog={catalog}
        isLoading={false}
        isActing={false}
        onRefresh={() => {
          // no-op for e2e harness
        }}
        onInstall={handleInstall}
        onUpdateStatus={() => {
          // no-op for e2e harness
        }}
        onUninstall={() => {
          // no-op for e2e harness
        }}
        onRegisterSkill={handleRegister}
      />

      <section className="rounded border bg-slate-50 p-3">
        <h2 className="mb-2 text-sm font-semibold">Captured Payload</h2>
        <pre data-testid="install-payload" className="overflow-auto text-xs leading-5 text-slate-700">
          {JSON.stringify(responsePayload, null, 2)}
        </pre>
      </section>
    </main>
  );
}
