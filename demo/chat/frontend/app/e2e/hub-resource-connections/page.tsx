'use client';

import { useState } from 'react';
import HubModelSettings from '@/components/dialogs/HubModelSettings';
import HubDatabaseConnections from '@/components/dialogs/HubDatabaseConnections';
import HubResourceStatus from '@/components/dialogs/HubResourceStatus';
import { useDatabase } from '@/hooks/useDatabase';
import type { HubSavedConnection } from '@/lib/hub-connections';

export default function HubResourceConnectionsPage() {
  const [scope, setScope] = useState('session-a');
  const [saved, setSaved] = useState<HubSavedConnection | null>(null);
  const database = useDatabase({ currentUser: 'test-user', sessionId: scope,
    modelProviderConfig: { id: 'hub', providerType: 'hub', label: 'Hub', description: '', baseUrl: '', apiKey: '', model: 'hub-route' },
    onRefreshWorkspace: async () => undefined });
  const apply = (connection: HubSavedConnection) => {
    setSaved(connection); database.setDbType(connection.dbType);
    database.setDbConfig({ host: '', port: '', user: '', password: '', ...connection.config });
  };
  return <main className="mx-auto max-w-4xl space-y-6 p-4">
    <button onClick={() => { setScope('session-b'); setSaved(null); }}>切换会话</button>
    <HubResourceStatus key={`status:${scope}`} />
    <HubModelSettings key={`model:${scope}`} />
    <HubDatabaseConnections key={`database:${scope}`} onSaved={apply} onVerified={database.applyHubVerification} onVerificationStarted={database.clearHubVerification} selectedResourceId={saved?.config.hub_resource_id} />
    <pre data-testid="saved-connection">{saved ? JSON.stringify(saved) : ''}</pre>
    <button onClick={database.testConnection}>测试当前数据源</button>
    <p data-testid="database-tested">{database.isDbTested ? '查询就绪' : '待验证'}</p>
    <button onClick={database.loadDbContext}>读取当前结构</button>
    <p data-testid="database-context">{database.dbContextSummary}</p>
  </main>;
}
