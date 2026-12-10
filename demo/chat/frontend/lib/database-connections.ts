/**
 * 数据库连接的公共规则：类型归一、默认端口、按类型隔离的参数，以及“每一路连接相互独立”的条目模型。
 * 这里只有纯函数，界面（useDatabase、系统设置、SQL 对话框）和 e2e 单测共用同一套规则。
 */

/** 连接参数的完整形状。某一路连接用不到的字段保持为空，不带入别的类型的值。 */
export interface DbConfig {
  host: string;
  port: string;
  user: string;
  password: string;
  database: string;
  properties: string;
  region: string;
  use_env_credentials: boolean;
  tunnel_endpoint: string;
  logview_host: string;
  quota_name: string;
  endpoint_mode: string;
  schema: string;
  /** MaxCompute 结果读取方式：空为自动，"true" 优先 Tunnel，"false" 仅 Result 接口 */
  use_instance_tunnel: string;
}

/** 已保存到账户配置里的一条连接 */
export interface SavedDatabaseConnection {
  id: string;
  dbType: string;
  /** 连接名称 */
  label: string;
  /** 只含该类型用得到的字段，其余为空 */
  config: DbConfig;
}

/**
 * 连接列表里的一路连接。表单改的是 label / dbType / config，saved 是上一次保存下来的版本；
 * 两者不一致就是“有未保存的修改”。
 */
export interface DbConnectionEntry {
  id: string;
  label: string;
  dbType: string;
  config: DbConfig;
  /** 已保存到账户配置里的版本；null 表示这一路还没保存过 */
  saved: SavedDatabaseConnection | null;
  /** 最近一次测试通过时的参数指纹；与当前参数一致才显示为测试通过 */
  testedKey: string | null;
}

// 浏览 MaxCompute 实际物理表时每页的数量：两万张表的项目里一页 50 张要翻几百页，默认 200 张。
export const MAXCOMPUTE_PAGE_SIZES = [50, 200, 500] as const;

export const EMPTY_DB_CONFIG: DbConfig = Object.freeze({
  host: "",
  port: "",
  user: "",
  password: "",
  database: "",
  properties: "",
  region: "",
  use_env_credentials: false,
  tunnel_endpoint: "",
  logview_host: "",
  quota_name: "",
  endpoint_mode: "",
  schema: "",
  use_instance_tunnel: "",
}) as DbConfig;

export const normalizeDbType = (type: string): string => {
  const normalized = (type || "").toLowerCase();
  const supported = new Set([
    "mysql", "postgresql", "mssql", "oracle", "sqlite",
    "gbase", "rds_mysql", "rds_postgresql", "polardb_mysql", "polardb_postgresql",
    "analyticdb_mysql", "analyticdb_postgresql", "maxcompute", "dataworks", "clickhouse", "mongodb",
  ]);
  if (supported.has(normalized)) return normalized;
  // Standard aliases
  if (normalized === "postgres") return "postgresql";
  if (normalized === "sqlserver") return "mssql";
  if (["gbase8a", "gbase_8a", "gbase-8a"].includes(normalized)) return "gbase";
  // MaxCompute / ODPS
  if (["odps", "mc", "aliyun_odps"].includes(normalized)) return "maxcompute";
  if (["data_works", "aliyun_dataworks"].includes(normalized)) return "dataworks";
  // MongoDB
  if (normalized === "mongo") return "mongodb";
  // Aliyun RDS / PolarDB / ADS — keep provider identity, backend maps to protocol
  if (["rds", "rds_mysql", "aliyun_rds_mysql"].includes(normalized)) return "rds_mysql";
  if (["rds_postgresql", "rds_pg", "aliyun_rds_postgresql"].includes(normalized)) return "rds_postgresql";
  if (["polardb", "polardb_mysql", "aliyun_polardb_mysql"].includes(normalized)) return "polardb_mysql";
  if (["polardb_pg", "polardb_postgresql", "aliyun_polardb_postgresql"].includes(normalized)) return "polardb_postgresql";
  if (["ads", "analyticdb", "analyticdb_mysql", "adb"].includes(normalized)) return "analyticdb_mysql";
  if (["analyticdb_postgresql", "analyticdb_pg", "adb_pg"].includes(normalized)) return "analyticdb_postgresql";
  return normalized || "mysql";
};

export const getProtocolDbType = (type: string): string => {
  const normalized = normalizeDbType(type);
  if (["gbase", "rds_mysql", "polardb_mysql", "analyticdb_mysql"].includes(normalized)) return "mysql";
  if (["rds_postgresql", "polardb_postgresql", "analyticdb_postgresql"].includes(normalized)) return "postgresql";
  return normalized;
};

export const getDefaultPort = (type: string): string => {
  const map: Record<string, string> = {
    mysql: "3306", gbase: "5258", rds_mysql: "3306", rds_postgresql: "5432",
    polardb_mysql: "3306", polardb_postgresql: "5432",
    analyticdb_mysql: "3306", analyticdb_postgresql: "5432",
    postgresql: "5432", mssql: "1433", oracle: "1521",
    clickhouse: "8123", mongodb: "27017",
    // maxcompute / dataworks use endpoint or region — no port
  };
  return map[normalizeDbType(type)] || map[getProtocolDbType(type)] || "";
};

/** MaxCompute/ODPS 类型不使用传统 host/port，而是 endpoint URL */
export const isOdpsType = (type: string): boolean => normalizeDbType(type) === "maxcompute";
export const isDataWorksType = (type: string): boolean => normalizeDbType(type) === "dataworks";
export const isEndpointStyleDbType = (type: string): boolean => isOdpsType(type) || isDataWorksType(type);

type ConnectionFieldType = "sqlite" | "maxcompute" | "dataworks" | "standard";

export const connectionFieldType = (dbType: string): ConnectionFieldType => {
  const normalized = normalizeDbType(dbType);
  if (normalized === "sqlite") return "sqlite";
  if (normalized === "maxcompute") return "maxcompute";
  if (normalized === "dataworks") return "dataworks";
  return "standard";
};

// 每种类型用得到的字段。发给后端和保存的都是这张表里的字段，别的类型的参数不会混进来。
const CONNECTION_FIELDS: Record<ConnectionFieldType, ReadonlyArray<keyof DbConfig>> = {
  sqlite: ["database"],
  maxcompute: [
    "host", "database", "user", "password", "properties", "use_env_credentials",
    "tunnel_endpoint", "logview_host", "quota_name", "endpoint_mode", "schema", "use_instance_tunnel",
  ],
  dataworks: ["host", "region", "database", "user", "password", "properties"],
  // 普通关系库统一带上连接属性：界面上只有部分类型显示它，但已保存的值读入时不能丢
  standard: ["host", "port", "user", "password", "database", "properties"],
};

const asText = (value: unknown): string => {
  if (typeof value === "string") return value.trim();
  if (value === undefined || value === null) return "";
  return String(value).trim();
};

/** 结果读取方式：空表示自动；其余按后端的判定归成 true / false。 */
const asReadMode = (value: unknown): string => {
  if (value === undefined || value === null || (typeof value === "string" && !value.trim())) return "";
  if (value === true || value === false) return value ? "true" : "false";
  return ["1", "true", "yes", "y", "on", "require", "required"].includes(String(value).trim().toLowerCase())
    ? "true"
    : "false";
};

/**
 * “连接属性”里写的读取方式（use_instance_tunnel=…），只用来提示：连接参数里单独选了方式时以选中的为准。
 */
export const readModeFromProperties = (properties: string): string => {
  for (const item of String(properties || "").split(/[\n;&]+/)) {
    const [key, ...rest] = item.trim().split("=");
    if (rest.length && ["use_instance_tunnel", "instanceTunnel"].includes((key || "").trim())) {
      return asReadMode(rest.join("="));
    }
  }
  return "";
};

const asBoolean = (value: unknown): boolean => {
  if (typeof value === "string") return ["true", "1"].includes(value.trim().toLowerCase());
  return value === true || value === 1;
};

/** 某种类型自己的默认参数：只带主机、端口这类起点值，账号、密码、库名一律从空开始。 */
export const defaultConfigForDbType = (dbType: string): DbConfig => {
  const config: DbConfig = { ...EMPTY_DB_CONFIG };
  if (connectionFieldType(dbType) !== "standard") return config;
  config.host = "localhost";
  config.port = getDefaultPort(dbType);
  config.user = normalizeDbType(dbType) === "mysql" ? "root" : "";
  return config;
};

/** 只取出该类型用得到的字段；用不到的字段一律留空。 */
export function scopeConfigForDbType(
  dbType: string,
  source: Record<string, unknown> | Partial<DbConfig> | null | undefined,
): DbConfig {
  const config: DbConfig = { ...EMPTY_DB_CONFIG };
  // 兼容后端认可的另一种写法：jdbc_properties、region_id
  const input: Record<string, unknown> = source ? { ...source } : {};
  CONNECTION_FIELDS[connectionFieldType(dbType)].forEach((field) => {
    switch (field) {
      case "host":
        config.host = asText(input.host);
        break;
      case "port":
        config.port = asText(input.port);
        break;
      case "user":
        config.user = asText(input.user);
        break;
      // 密码原样保留，不做去空格
      case "password":
        config.password = typeof input.password === "string" ? input.password : "";
        break;
      case "database":
        config.database = asText(input.database);
        break;
      case "properties":
        config.properties = asText(input.properties || input.jdbc_properties);
        break;
      case "region":
        config.region = asText(input.region || input.region_id);
        break;
      case "use_env_credentials":
        config.use_env_credentials = asBoolean(input.use_env_credentials);
        break;
      case "tunnel_endpoint":
        config.tunnel_endpoint = asText(input.tunnel_endpoint);
        break;
      case "logview_host":
        config.logview_host = asText(input.logview_host);
        break;
      case "quota_name":
        config.quota_name = asText(input.quota_name);
        break;
      case "endpoint_mode":
        config.endpoint_mode = asText(input.endpoint_mode);
        break;
      case "schema":
        config.schema = asText(input.schema);
        break;
      case "use_instance_tunnel":
        config.use_instance_tunnel = asReadMode(input.use_instance_tunnel);
        break;
    }
  });
  return config;
}

/**
 * 发给后端、也用来保存的参数：只含该类型用得到的字段。
 * 这里的补全（主机、端口、Endpoint 类型的默认值）与测试连接保持一致。
 */
export function connectionConfigForRequest(dbType: string, config: DbConfig): Record<string, string | boolean> {
  switch (connectionFieldType(dbType)) {
    case "sqlite":
      return { database: asText(config.database) };
    case "maxcompute": {
      const readMode = asReadMode(config.use_instance_tunnel);
      return {
        host: asText(config.host),
        database: asText(config.database),
        user: config.use_env_credentials ? "" : asText(config.user),
        password: config.use_env_credentials ? "" : config.password || "",
        properties: asText(config.properties),
        use_env_credentials: Boolean(config.use_env_credentials),
        tunnel_endpoint: asText(config.tunnel_endpoint),
        logview_host: asText(config.logview_host),
        quota_name: asText(config.quota_name),
        schema: asText(config.schema),
        endpoint_mode: asText(config.endpoint_mode) || "public",
        // 不传表示自动，由服务端按 PyODPS 默认方式读取
        ...(readMode ? { use_instance_tunnel: readMode } : {}),
      };
    }
    case "dataworks": {
      const region = asText(config.host) || asText(config.region);
      return {
        host: region,
        region,
        database: asText(config.database),
        user: asText(config.user),
        password: config.password || "",
        properties: asText(config.properties),
      };
    }
    default:
      return {
        host: asText(config.host) || "localhost",
        port: asText(config.port) || getDefaultPort(dbType),
        user: asText(config.user),
        password: config.password || "",
        database: asText(config.database),
        properties: asText(config.properties),
      };
  }
}

/** 必填项检查；返回提示文字，没有问题时返回 null。 */
export function validateConnectionConfig(dbType: string, config: DbConfig): string | null {
  const normalizedType = normalizeDbType(dbType);
  if (!asText(config.database)) {
    if (normalizedType === "sqlite") return "请填写 SQLite 文件路径";
    if (normalizedType === "maxcompute") return "请填写 ODPS / MaxCompute Project 名称";
    if (normalizedType === "dataworks") return "请填写 DataWorks Project 名称或 ID";
    return "请填写数据库名称";
  }
  if (normalizedType === "maxcompute" && !asText(config.host)) return "请填写 ODPS Endpoint 地址";
  if (normalizedType === "dataworks" && !(asText(config.host) || asText(config.region))) return "请填写 DataWorks Region ID";
  if (connectionFieldType(normalizedType) === "standard") {
    const port = asText(config.port) || getDefaultPort(normalizedType);
    if (port && !/^\d+$/.test(port)) return "端口必须为数字";
  }
  return null;
}

/** 参数指纹：类型和参数完全相同才相等，用来判断“测试通过的状态是否还是当前参数”。 */
export const connectionFingerprint = (dbType: string, config: DbConfig): string =>
  JSON.stringify([normalizeDbType(dbType), connectionConfigForRequest(dbType, config)]);

/**
 * 这一路连接“连到哪里”。已保存的连接只在目标不变时原地更新（密码、连接属性、名称）；
 * 目标变了就是另一路连接，保存时另存为新连接，原来的那条保持不变。
 */
export function connectionTargetKey(dbType: string, config: DbConfig): string {
  const normalizedType = normalizeDbType(dbType);
  const request = connectionConfigForRequest(dbType, config);
  switch (connectionFieldType(normalizedType)) {
    case "sqlite":
      return JSON.stringify([normalizedType, request.database]);
    case "maxcompute":
    case "dataworks":
      return JSON.stringify([normalizedType, request.host, request.database]);
    default:
      return JSON.stringify([normalizedType, request.host, request.port, request.user, request.database]);
  }
}

/** 名称加参数；与已保存版本不一致就是“有未保存的修改”。 */
export const connectionFormKey = (form: { label: string; dbType: string; config: DbConfig }): string =>
  JSON.stringify([asText(form.label), connectionFingerprint(form.dbType, form.config)]);

export const isDbConnectionDirty = (entry: DbConnectionEntry): boolean =>
  !entry.saved || connectionFormKey(entry) !== connectionFormKey(entry.saved);

export const isDbConnectionTargetChanged = (entry: DbConnectionEntry): boolean =>
  entry.saved !== null
  && connectionTargetKey(entry.dbType, entry.config) !== connectionTargetKey(entry.saved.dbType, entry.saved.config);

export const isDbConnectionTested = (entry: DbConnectionEntry): boolean =>
  entry.testedKey !== null && entry.testedKey === connectionFingerprint(entry.dbType, entry.config);

/**
 * 新连接的默认名称：第一路叫连接一，之后依次是连接二、连接三……
 * 已经改过名的连接也算在总数里，所以第二路即使第一路改了名，仍然叫连接二。
 */
export function nextConnectionName(labels: ReadonlyArray<string>): string {
  const taken = new Set(labels.map((label) => asText(label)));
  let highest = 0;
  for (let index = 1; index <= 99; index += 1) {
    if (taken.has(`连接${toChineseNumber(index)}`)) highest = index;
  }
  let index = Math.max(highest, labels.length) + 1;
  while (taken.has(`连接${toChineseNumber(index)}`)) index += 1;
  return `连接${toChineseNumber(index)}`;
}

export function toChineseNumber(value: number): string {
  if (!Number.isInteger(value) || value < 1 || value > 99) return String(value);
  const digits = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九"];
  const tens = Math.floor(value / 10);
  const ones = value % 10;
  if (tens === 0) return digits[ones];
  const head = tens === 1 ? "" : digits[tens];
  return ones === 0 ? `${head}十` : `${head}十${digits[ones]}`;
}

/** 新连接的标识：创建时生成一次，之后保存都更新自己这一条。格式与后端新建连接时生成的一致。 */
export function newConnectionId(): string {
  const cryptoApi = typeof globalThis !== "undefined" ? globalThis.crypto : undefined;
  const random = typeof cryptoApi?.randomUUID === "function"
    ? cryptoApi.randomUUID().replace(/-/g, "")
    : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`.padEnd(32, "0").slice(0, 32);
  return `db_${random}`;
}

export const createDbConnectionEntry = (init: {
  id: string;
  label: string;
  dbType?: string;
  config?: Record<string, unknown> | Partial<DbConfig> | null;
  saved?: SavedDatabaseConnection | null;
}): DbConnectionEntry => {
  const dbType = normalizeDbType(init.dbType ?? "mysql");
  return {
    id: init.id,
    label: init.label,
    dbType,
    config: scopeConfigForDbType(dbType, init.config ?? defaultConfigForDbType(dbType)),
    saved: init.saved ?? null,
    testedKey: null,
  };
};

export const entryFromSavedConnection = (saved: SavedDatabaseConnection): DbConnectionEntry =>
  createDbConnectionEntry({ id: saved.id, label: saved.label, dbType: saved.dbType, config: saved.config, saved });

/** 已保存的连接：分析、预览等功能只用这些，不带表单里还没保存的修改。 */
export const savedDbConnectionsFromEntries = (entries: ReadonlyArray<DbConnectionEntry>): SavedDatabaseConnection[] =>
  entries.filter((entry) => entry.saved !== null).map((entry) => entry.saved as SavedDatabaseConnection);

/** 当前表单显示的那一路：记着的连接已不在列表里时，退到第一路。 */
export const resolveActiveDbConnection = (
  entries: ReadonlyArray<DbConnectionEntry>,
  activeId: string,
): DbConnectionEntry | null =>
  entries.find((entry) => entry.id === activeId) ?? entries[0] ?? null;

export function updateDbConnectionEntry(
  entries: ReadonlyArray<DbConnectionEntry>,
  id: string,
  update: (entry: DbConnectionEntry) => DbConnectionEntry,
): DbConnectionEntry[] {
  let changed = false;
  const next = entries.map((entry) => {
    if (entry.id !== id) return entry;
    const updated = update(entry);
    if (updated !== entry) changed = true;
    return updated;
  });
  return changed ? next : [...entries];
}

/** 换类型：只把这一路的参数换成新类型自己的默认值，别的类型的值一律不带过来。 */
export const changeDbConnectionType = (entry: DbConnectionEntry, nextType: string): DbConnectionEntry => {
  const normalizedNextType = normalizeDbType(nextType);
  if (normalizeDbType(entry.dbType) === normalizedNextType) return entry;
  return { ...entry, dbType: normalizedNextType, config: defaultConfigForDbType(normalizedNextType) };
};

export const removeDbConnectionEntry = (entries: ReadonlyArray<DbConnectionEntry>, id: string): DbConnectionEntry[] =>
  entries.filter((entry) => entry.id !== id);

/** 撤销修改：保存过的回到已保存版本；从没保存过的直接从列表里移除。 */
export function revertDbConnectionEntry(
  entries: ReadonlyArray<DbConnectionEntry>,
  id: string,
): DbConnectionEntry[] {
  const index = entries.findIndex((entry) => entry.id === id);
  if (index < 0) return [...entries];
  const entry = entries[index];
  if (!entry.saved) return [...entries.slice(0, index), ...entries.slice(index + 1)];
  return [
    ...entries.slice(0, index),
    { ...entry, label: entry.saved.label, dbType: entry.saved.dbType, config: { ...entry.saved.config } },
    ...entries.slice(index + 1),
  ];
}

/**
 * 把后端保存成功的那一条写回列表。
 * - forkFromId：目标变了、另存为新连接时，原来那一路回到它自己的已保存版本。
 * - savedFormKey：发出请求时的表单内容；请求期间用户又改了表单的话，保留新的输入，只更新已保存版本。
 */
export function applySavedDbConnection(
  entries: ReadonlyArray<DbConnectionEntry>,
  saved: SavedDatabaseConnection,
  options: { forkFromId?: string; savedFormKey?: string | null; testedKey?: string | null } = {},
): DbConnectionEntry[] {
  const index = entries.findIndex((entry) => entry.id === saved.id);
  let next: DbConnectionEntry[];
  if (index < 0) {
    next = [...entries, { ...entryFromSavedConnection(saved), testedKey: options.testedKey ?? null }];
  } else {
    const current = entries[index];
    const keepNewerInput = Boolean(options.savedFormKey) && connectionFormKey(current) !== options.savedFormKey;
    next = [...entries];
    next[index] = {
      ...current,
      saved,
      ...(keepNewerInput ? {} : { label: saved.label, dbType: saved.dbType, config: { ...saved.config } }),
      testedKey: options.testedKey ?? current.testedKey,
    };
  }
  if (!options.forkFromId || options.forkFromId === saved.id) return next;
  const origin = next.find((entry) => entry.id === options.forkFromId);
  if (!origin || !origin.saved) return next;
  return updateDbConnectionEntry(next, origin.id, (entry) => ({
    ...entry,
    label: entry.saved?.label ?? entry.label,
    dbType: entry.saved?.dbType ?? entry.dbType,
    config: { ...(entry.saved?.config ?? entry.config) },
  }));
}

/**
 * 用账户里已保存的连接重建列表（加载配置、切换账户、载入配置快照）。
 * form 是随配置一起带回来的表单：对应某一路已保存连接就选中它，否则作为一路未保存的连接保留。
 */
export function buildDbConnectionEntries(
  saved: ReadonlyArray<SavedDatabaseConnection>,
  form?: { dbType?: unknown; config?: unknown } | null,
): { entries: DbConnectionEntry[]; activeId: string } {
  const entries = saved.map(entryFromSavedConnection);
  const firstId = entries[0]?.id ?? "";
  if (!form) return { entries, activeId: firstId };
  const dbType = normalizeDbType(String(form.dbType || entries[0]?.dbType || "mysql"));
  const source = form.config && typeof form.config === "object" ? (form.config as Record<string, unknown>) : {};
  const config = scopeConfigForDbType(dbType, source);
  if (!config.database) return { entries, activeId: firstId };
  const fingerprint = connectionFingerprint(dbType, config);
  const matched = entries.find((entry) => entry.dbType === dbType && connectionFingerprint(entry.dbType, entry.config) === fingerprint);
  if (matched) return { entries, activeId: matched.id };
  const draft = createDbConnectionEntry({
    id: newConnectionId(),
    label: nextConnectionName(entries.map((entry) => entry.label)),
    dbType,
    config,
  });
  return { entries: [...entries, draft], activeId: draft.id };
}

/**
 * 保存某一路连接前的决定：
 * - 目标没变：更新自己这一条（标识不变）；
 * - 已保存的连接改了目标：用新标识另存为新连接，原来那条保持不变；
 * - 名称留空、或另存时没另起名字：用默认名称“连接N”。
 */
export function planDbConnectionSave(
  entries: ReadonlyArray<DbConnectionEntry>,
  entry: DbConnectionEntry,
): { connectionId: string; forkFromId: string; label: string; labelConflict: boolean } {
  const forkFromId = isDbConnectionTargetChanged(entry) ? entry.id : "";
  const ownName = asText(entry.label);
  // 这一路保存后列表里还有哪些连接：另存时原来那条还在；从没保存过的这一路自己不算数
  const remaining = entries.filter((item) => item.id !== entry.id || Boolean(forkFromId));
  const defaultName = nextConnectionName(remaining.map((item) => item.label));
  // 另存时如果还叫原来的名字，就改用默认名称，不与原来那条重名
  const label = forkFromId
    ? (ownName && ownName !== asText(entry.saved?.label) ? ownName : defaultName)
    : (ownName || defaultName);
  const labelConflict = findConnectionLabelConflict(entries, label, forkFromId ? "" : entry.id) !== undefined;
  return { connectionId: forkFromId ? newConnectionId() : entry.id, forkFromId, label, labelConflict };
}

/** 名称不能重复：分析时 SQL 靠名称或标识指明目标库，重名会分不清。 */
export function findConnectionLabelConflict(
  entries: ReadonlyArray<DbConnectionEntry>,
  label: string,
  excludeId: string = "",
): DbConnectionEntry | undefined {
  const wanted = asText(label);
  if (!wanted) return undefined;
  return entries.find((entry) => entry.id !== excludeId && asText(entry.label) === wanted);
}

export const sanitizeDbSourceToken = (value: unknown) =>
  String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

/** 旧数据没有标识时，按“类型 + 目标库”推出一个稳定的标识。 */
export const buildDatabaseConnectionId = (dbType: string, config: Record<string, unknown>) => {
  const normalizedType = normalizeDbType(dbType);
  const dbName = sanitizeDbSourceToken(config.database);
  if (normalizedType === "sqlite") {
    return `db_${normalizedType}_${dbName || "local"}`;
  }
  const host = sanitizeDbSourceToken(config.host);
  const port = sanitizeDbSourceToken(config.port);
  const user = sanitizeDbSourceToken(config.user);
  return `db_${normalizedType}_${host || "localhost"}_${port || "default"}_${user || "user"}_${dbName || "database"}`;
};

export const defaultConnectionLabel = (dbType: string, config: DbConfig): string => {
  const normalizedType = normalizeDbType(dbType);
  if (normalizedType === "sqlite") return `${normalizedType}@${config.database}`;
  return `${normalizedType}@${config.user || "anonymous"}@${config.host || "localhost"}:${config.port || "default"}/${config.database}`;
};

/** 读入账户里保存的连接：每种类型只保留自己的字段；没有库名的条目无法使用，不列出。 */
export const normalizeSavedDbConnections = (connections: unknown): SavedDatabaseConnection[] => {
  if (!Array.isArray(connections)) {
    return [];
  }

  const normalized: SavedDatabaseConnection[] = [];
  const seenIds = new Set<string>();

  connections.forEach((raw, index) => {
    if (!raw || typeof raw !== "object") {
      return;
    }

    const source = raw as Record<string, unknown>;
    const dbType = normalizeDbType(String(source.dbType || source.db_type || "mysql"));
    const sourceConfig =
      source.config && typeof source.config === "object"
        ? (source.config as Record<string, unknown>)
        : {};
    const config = scopeConfigForDbType(dbType, sourceConfig);

    if (!config.database) {
      return;
    }

    const fallbackId = buildDatabaseConnectionId(dbType, config as unknown as Record<string, unknown>);
    const incomingId = String(source.id || "").trim();
    const candidateId = incomingId || fallbackId || `db_source_${index + 1}`;
    const uniqueId = seenIds.has(candidateId) ? `${candidateId}_${index + 1}` : candidateId;
    seenIds.add(uniqueId);

    normalized.push({
      id: uniqueId,
      dbType,
      label: asText(source.label) || defaultConnectionLabel(dbType, config),
      config,
    });
  });

  return normalized;
};
