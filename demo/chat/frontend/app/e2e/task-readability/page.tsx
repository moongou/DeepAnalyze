import { notFound } from 'next/navigation';
import { TaskReadabilityHarness } from './TaskReadabilityHarness';

export default function TaskReadabilityPage() {
  if (process.env.NODE_ENV !== 'development') notFound();
  return <TaskReadabilityHarness />;
}
