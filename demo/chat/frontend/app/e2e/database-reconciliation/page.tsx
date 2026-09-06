import { DatabaseKnowledgeReconciliation } from "@/components/dialogs/DatabaseKnowledgeReconciliation";


export default function DatabaseReconciliationPage() {
  return <main className="mx-auto max-w-5xl px-4 py-6">
    <h1 className="mb-4 text-lg font-semibold">数据库探查订正验证</h1>
    <DatabaseKnowledgeReconciliation sources={[{ id: "customs", label: "海关业务库" }]} />
  </main>;
}
