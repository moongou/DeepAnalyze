"use client";

import { useState } from "react";
import { BusinessKnowledgePanel } from "@/components/dialogs/BusinessKnowledgePanel";
import { Button } from "@/components/ui/button";

const parsingModel = {
  id: "e2e", providerType: "openai_compatible", label: "E2E", description: "",
  baseUrl: "http://localhost:8000/v1", model: "test", apiKey: "",
};

export function KnowledgeHarness() {
  const [user, setUser] = useState("alice");
  return <main className="mx-auto max-w-5xl px-4 py-6">
    <div className="mb-4 flex flex-wrap items-center gap-3"><p className="text-sm">本机知识库组件验证 · {user}</p>
      <Button type="button" variant="outline" onClick={() => setUser("bob")}>切换到 bob</Button>
    </div>
    <BusinessKnowledgePanel currentUser={user} modelProvider={parsingModel} />
  </main>;
}
