import { notFound } from 'next/navigation';
import { KnowledgeManagementHarness } from './KnowledgeManagementHarness';
export default function KnowledgeManagementPage() {
  if (process.env.NODE_ENV !== 'development') notFound();
  return <KnowledgeManagementHarness />;
}
