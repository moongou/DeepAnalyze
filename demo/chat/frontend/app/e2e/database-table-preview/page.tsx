import { DatabaseTablePreview } from "@/components/dialogs/DatabaseTablePreview";

export default function DatabaseTablePreviewPage() {
  return <main className="mx-auto max-w-5xl px-4 py-6">
    <h1 className="mb-4 text-lg font-semibold">连接数据库样例预览验证</h1>
    <DatabaseTablePreview sources={[{ id: "customs", label: "海关业务库" }]} />
  </main>;
}
