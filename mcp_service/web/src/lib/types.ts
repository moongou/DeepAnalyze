export interface Overview {
  service: string;
  version: string;
  uptime_seconds: number;
  agent_ready: boolean;
  owner: string;
  listen: { host: string; port: number; admin_port: number | null };
  connection: {
    base_url: string;
    mcp_url: string;
    mcp_path: string;
    transport: string;
    public_base_url_configured: boolean;
  };
  data_dir: string;
  disk: { total: number; used: number; free: number };
  tokens: number;
  runs: { total: number; running: number; queued: number; active: number };
  restart_pending: string[];
  /** 运行在容器镜像中：监听端口是容器内端口，对外端口由 docker -p 映射。 */
  container?: boolean;
}

export interface SettingsValues {
  host: string;
  port: number | null;
  admin_port: number | null;
  public_base_url: string;
  owner: string;
  max_concurrent_runs: number;
  run_timeout_minutes: number;
  log_level: string;
}

export interface SettingsState {
  values: SettingsValues;
  env_locked: string[];
  env_names: Record<string, string>;
  restart_pending: string[];
  running: SettingsValues | null;
  data_dir: string;
  /** 运行在容器镜像中：监听地址与端口由环境变量决定，页面上不可修改。 */
  container?: boolean;
  paths: { settings: string; service: string; runs: string; logs: string; workspace: string };
}

export interface TokenRecord {
  id: string;
  name: string;
  created_at: number;
  expires_at: number | null;
  revoked_at: number | null;
  last_used_at: number | null;
}

export interface CreatedToken {
  token: string;
  record: TokenRecord;
}

export interface ModelProvider {
  id: string;
  providerType: string;
  label: string;
  description?: string;
  baseUrl: string;
  model: string;
  apiKey: string;
  headers: Record<string, string>;
}

export interface ModelRole {
  providers: ModelProvider[];
  selected_id: string;
}

export interface ModelConfig {
  providers: ModelProvider[];
  selected_id: string;
  roles: Record<string, ModelRole>;
  server_default_provider: { base_url: string; model: string; provider_type: string; has_api_key: boolean };
}

export interface SourceConnection {
  id: string;
  label: string;
  dbType: string;
  config: Record<string, unknown>;
}

export interface TablePage {
  success?: boolean;
  message?: string;
  tables: { name: string; display_name: string }[];
  total_available: number;
  total_matched: number;
  offset: number;
  limit: number;
  has_more: boolean;
}

export interface ColumnInfo {
  name: string;
  type: string;
  comment: string;
  nullable?: boolean;
}

export interface TableDetail {
  table_name: string;
  schema: string;
  comment: string;
  columns: ColumnInfo[];
  partition_columns?: ColumnInfo[];
  sample_rows?: { columns: string[]; rows: Record<string, unknown>[] };
}

export type RunStatusCode = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface RunBrief {
  run_id: string;
  session_id: string;
  question: string;
  status: RunStatusCode;
  phase: string;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  events: number;
  error: string;
  artifacts: number;
}

export interface TaskSummary {
  tracking: string;
  total: number;
  pending: number;
  in_progress: number;
  awaiting_review: number;
  completed: number;
  blocked: number;
  skipped: number;
  all_completed: boolean;
  active_task?: string | null;
  /** 自上次有任务通过验收或被判定受阻以来，连续执行的次数与经过的秒数（服务端由任务账本得出）。 */
  executions_since_progress?: number;
  seconds_since_progress?: number;
}

export interface RunStatus {
  run_id: string;
  session_id: string;
  status: RunStatusCode;
  phase: string;
  question: string;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  elapsed_seconds: number;
  events: number;
  output_chars: number;
  tasks: TaskSummary | null;
  output_tail: string;
  error: { message: string } | null;
  hint: string;
}

export interface Artifact {
  name: string;
  format: string;
  bytes: number;
  sha256: string;
  path: string;
}

export interface RunResult {
  run_id: string;
  session_id: string;
  status: RunStatusCode;
  finished_at: number | null;
  answer_md: string | null;
  report_md: string | null;
  report_name: string | null;
  truncated: boolean;
  artifacts: Artifact[];
  error: { message: string } | null;
}

export interface RunEvent {
  seq: number;
  ts: number | null;
  type: string;
  text?: string;
  message?: string;
}

export interface McpToolInfo {
  name: string;
  title?: string;
  description?: string;
  inputSchema: Record<string, unknown>;
  annotations?: Record<string, unknown>;
}

export interface TestResult {
  success: boolean;
  message: string;
  [key: string]: unknown;
}

export interface KnowledgeStats {
  documents: number;
  ready_documents: number;
  failed_documents: number;
  entries: number;
  tables: number;
  fields: number;
  rules: number;
  enabled: boolean;
  namespaces: string[];
  fts_available: boolean;
  [key: string]: unknown;
}
