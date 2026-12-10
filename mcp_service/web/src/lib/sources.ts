/**
 * 数据源表单用的字段规则。字段名与应用（网页版“数据库设置”）保存的完全一致：MaxCompute 的服务 Endpoint、
 * Project、Access Key ID / Secret 分别记在 host、database、user、password 里，结果读取方式记在
 * use_instance_tunnel 里。两边共用同一份已保存的连接，在任一边保存，另一边都能原样读出来。
 * 这里只有纯函数，不引入其他模块，单测直接在 Node 里执行。
 */
export type SourceConfig = Record<string, unknown>;

export const READ_MODE_AUTO = "auto";
export const READ_MODES = [
  { value: READ_MODE_AUTO, label: "自动（优先 Tunnel，失败回退 Result 接口）" },
  { value: "false", label: "仅 Result 接口（私网没有 Tunnel 路由时选用）" },
  { value: "true", label: "优先 Tunnel（失败回退 Result 接口）" },
] as const;
export type ReadMode = (typeof READ_MODES)[number]["value"];

const TRUTHY = ["1", "true", "yes", "y", "on", "require", "required"];

export function textOf(config: SourceConfig, key: string): string {
  const value = config[key];
  return value === undefined || value === null ? "" : String(value);
}

function blank(value: unknown): boolean {
  return value === undefined || value === null || (typeof value === "string" && !value.trim());
}

/** 服务端保存的是布尔值；没有或空白表示自动，其余按应用的判定归成 true / false。 */
export function readModeOf(config: SourceConfig): ReadMode {
  const value = config.use_instance_tunnel;
  if (blank(value)) return READ_MODE_AUTO;
  return value === true || TRUTHY.includes(String(value).trim().toLowerCase()) ? "true" : "false";
}

/** 选“自动”时去掉这个字段，交给服务端按默认方式读取；只有明确选过才保存。 */
export function withReadMode(config: SourceConfig, mode: ReadMode): SourceConfig {
  const next = { ...config };
  if (mode === READ_MODE_AUTO) delete next.use_instance_tunnel;
  else next.use_instance_tunnel = mode;
  return next;
}

export const DEFAULT_PORTS: Record<string, string> = {
  postgresql: "5432",
  mysql: "3306",
  oracle: "1521",
  sqlserver: "1433",
  dm: "5236",
  kingbase: "54321",
  gaussdb: "5432",
};

export function newConfig(dbType: string): SourceConfig {
  if (dbType === "maxcompute") {
    return {
      host: "",
      database: "",
      user: "",
      password: "",
      tunnel_endpoint: "",
      logview_host: "",
      quota_name: "",
      schema: "",
      properties: "",
    };
  }
  return {
    host: "",
    port: DEFAULT_PORTS[dbType] ?? "",
    database: "",
    user: "",
    password: "",
    properties: "",
  };
}

/** 表单里显示的连接目标摘要，只含非密钥字段。 */
export function targetSummary(dbType: string, config: SourceConfig): string {
  if (dbType === "maxcompute") {
    return `project=${textOf(config, "database")} · endpoint=${textOf(config, "host")}`;
  }
  return `${textOf(config, "host")}:${textOf(config, "port")}/${textOf(config, "database")}`;
}
