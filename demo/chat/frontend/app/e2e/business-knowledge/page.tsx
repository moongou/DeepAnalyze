import { notFound } from "next/navigation";
import { KnowledgeHarness } from "./KnowledgeHarness";

export default function BusinessKnowledgeE2EPage() {
  if (process.env.NODE_ENV !== "development") notFound();
  return <KnowledgeHarness />;
}
