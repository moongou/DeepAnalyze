import { expect, test } from '@playwright/test';
import {
  applySavedDbConnection,
  buildDbConnectionEntries,
  changeDbConnectionType,
  connectionConfigForRequest,
  connectionFingerprint,
  connectionFormKey,
  connectionTargetKey,
  createDbConnectionEntry,
  defaultConfigForDbType,
  entryFromSavedConnection,
  findConnectionLabelConflict,
  isDbConnectionDirty,
  isDbConnectionTargetChanged,
  isDbConnectionTested,
  newConnectionId,
  nextConnectionName,
  normalizeSavedDbConnections,
  readModeFromProperties,
  planDbConnectionSave,
  removeDbConnectionEntry,
  resolveActiveDbConnection,
  revertDbConnectionEntry,
  savedDbConnectionsFromEntries,
  scopeConfigForDbType,
  toChineseNumber,
  updateDbConnectionEntry,
  type DbConnectionEntry,
  type SavedDatabaseConnection,
} from '../lib/database-connections';

const sortedKeys = (value: Record<string, unknown>) => Object.keys(value).sort();

const pgConnection = (overrides: Partial<SavedDatabaseConnection> = {}): SavedDatabaseConnection => ({
  id: 'db_pg_one',
  dbType: 'postgresql',
  label: '报关库',
  config: { ...defaultConfigForDbType('postgresql'), host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus' },
  ...overrides,
});

const odpsConnection = (overrides: Partial<SavedDatabaseConnection> = {}): SavedDatabaseConnection => ({
  id: 'db_odps_one',
  dbType: 'maxcompute',
  label: ' MaxCompute 生产 ',
  config: {
    ...defaultConfigForDbType('maxcompute'),
    host: 'http://service.vpc.maxcompute.aliyun.com/api',
    database: 'proj_a',
    user: 'LTAI5tExample',
    password: 'odps-secret',
    tunnel_endpoint: 'http://dt.vpc.maxcompute.aliyun.com',
    schema: 'sales',
    use_env_credentials: false,
    endpoint_mode: 'vpc',
  },
  ...overrides,
});

test('switching type starts from that type\'s own defaults and never carries another type\'s values', () => {
  let entry = createDbConnectionEntry({ id: 'db_a', label: '连接一', dbType: 'postgresql' });
  entry = updateDbConnectionEntry([entry], entry.id, (item) => ({
    ...item,
    config: { ...item.config, host: '10.0.0.5', user: 'reader', password: 'pg-secret', database: 'cus' },
  }))[0];

  entry = changeDbConnectionType(entry, 'ODPS');
  expect(entry.dbType).toBe('maxcompute');
  // 原来的主机、账号、密码、库名一个都不带过来
  expect(entry.config).toEqual(defaultConfigForDbType('maxcompute'));

  entry = changeDbConnectionType(entry, 'sqlite');
  expect(entry.config).toEqual(defaultConfigForDbType('sqlite'));

  // 再切回 PostgreSQL：还是它自己的默认值，不会冒出 MaxCompute 或别的连接填过的内容
  entry = changeDbConnectionType(entry, 'postgres');
  expect(entry.dbType).toBe('postgresql');
  expect(entry.config).toEqual(defaultConfigForDbType('postgresql'));
  expect(entry.config.password).toBe('');
  expect(entry.config.user).toBe('');

  // 同类型重复选择不改任何参数
  const before = entry;
  expect(changeDbConnectionType(entry, 'postgresql')).toBe(before);
});

test('each type only keeps its own fields when a saved config is read back', () => {
  // 线上真实出现过的情况：PostgreSQL 那条记录里混进了 MaxCompute 的字段
  const polluted = {
    id: 'db_pg',
    dbType: 'postgresql',
    label: 'postgresql@reader@10.0.0.5:5432/cus',
    config: {
      host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus',
      endpoint_mode: 'vpc', logview_host: 'http://logview.aliyun.com', quota_name: 'quota_a', region: 'cn-hangzhou',
      schema: 'sales', tunnel_endpoint: 'http://dt.cn-hangzhou.maxcompute.aliyun.com', use_env_credentials: true,
    },
  };
  const [pg] = normalizeSavedDbConnections([polluted]);
  expect(pg.config).toMatchObject({
    host: '10.0.0.5', port: '5432', user: 'reader', password: 'pg-secret', database: 'cus',
    endpoint_mode: '', logview_host: '', quota_name: '', region: '', schema: '', tunnel_endpoint: '', use_env_credentials: false,
  });
  expect(sortedKeys(connectionConfigForRequest(pg.dbType, pg.config))).toEqual(['database', 'host', 'password', 'port', 'properties', 'user']);

  const [odps] = normalizeSavedDbConnections([odpsConnection()]);
  expect(odps.config).toEqual(odpsConnection().config);
  expect(sortedKeys(connectionConfigForRequest(odps.dbType, odps.config))).toEqual([
    'database', 'endpoint_mode', 'host', 'logview_host', 'password', 'properties',
    'quota_name', 'schema', 'tunnel_endpoint', 'use_env_credentials', 'user',
  ].sort());

  // 结果读取方式：与 MCP 管理页共用同一项设置；没有选过时不发给后端，由 PyODPS 自动决定
  expect(scopeConfigForDbType('maxcompute', { host: 'ep', database: 'proj', use_instance_tunnel: false }).use_instance_tunnel).toBe('false');
  expect(scopeConfigForDbType('maxcompute', { host: 'ep', database: 'proj', use_instance_tunnel: 'true' }).use_instance_tunnel).toBe('true');
  expect(scopeConfigForDbType('maxcompute', { host: 'ep', database: 'proj', use_instance_tunnel: 'on' }).use_instance_tunnel).toBe('true');
  expect(scopeConfigForDbType('maxcompute', { host: 'ep', database: 'proj', use_instance_tunnel: '0' }).use_instance_tunnel).toBe('false');
  for (const unset of [undefined, null, '', '  ']) {
    expect(scopeConfigForDbType('maxcompute', { host: 'ep', database: 'proj', use_instance_tunnel: unset }).use_instance_tunnel).toBe('');
  }
  // 别的类型不保留这一项
  expect(scopeConfigForDbType('postgresql', { database: 'cus', use_instance_tunnel: 'false' }).use_instance_tunnel).toBe('');
  const chosen = connectionConfigForRequest('maxcompute', { ...defaultConfigForDbType('maxcompute'), host: 'ep', database: 'proj', use_instance_tunnel: 'false' });
  expect(chosen.use_instance_tunnel).toBe('false');
  expect(connectionConfigForRequest('maxcompute', { ...defaultConfigForDbType('maxcompute'), host: 'ep', database: 'proj' })).not.toHaveProperty('use_instance_tunnel');

  const [file] = normalizeSavedDbConnections([{ id: 'db_sqlite', dbType: 'sqlite', config: { database: '/data/cus.db', host: 'localhost', port: '3306', user: 'root' } }]);
  expect(file.label).toBe('sqlite@/data/cus.db');
  expect(scopeConfigForDbType('sqlite', file.config)).toEqual({ ...defaultConfigForDbType('sqlite'), database: '/data/cus.db' });
  expect(connectionConfigForRequest('sqlite', file.config)).toEqual({ database: '/data/cus.db' });
});

test('the read mode is part of the parameters but not of the target', () => {
  const saved = odpsConnection();
  const entry = entryFromSavedConnection(saved);
  const before = { ...entry, config: { ...entry.config, use_instance_tunnel: 'false' }, testedKey: connectionFingerprint(entry.dbType, { ...entry.config, use_instance_tunnel: 'false' }) };
  // 改读取方式：算有未保存的修改，测试状态要重新确认，但连接的还是同一个目标，不另存为新连接
  expect(isDbConnectionDirty(before)).toBe(true);
  expect(isDbConnectionTested(before)).toBe(true);
  expect(isDbConnectionTargetChanged(before)).toBe(false);
  expect(connectionTargetKey(entry.dbType, before.config)).toBe(connectionTargetKey(entry.dbType, entry.config));
  expect(connectionFingerprint(entry.dbType, before.config)).not.toBe(connectionFingerprint(entry.dbType, entry.config));
  expect(planDbConnectionSave([entry], before)).toMatchObject({ connectionId: saved.id, forkFromId: '' });
  // 没选过读取方式与明确选“自动”是一回事
  const auto = { ...entry, config: { ...entry.config, use_instance_tunnel: '' } };
  expect(connectionFingerprint(auto.dbType, auto.config)).toBe(connectionFingerprint(entry.dbType, { ...entry.config, use_instance_tunnel: '   ' }));
});

test('a read mode written in the connection properties is reported without being changed', () => {
  expect(readModeFromProperties('odps.sql.allow.fullscan=true\nuse_instance_tunnel=false')).toBe('false');
  expect(readModeFromProperties('use_instance_tunnel = True;limit_instance_tunnel=false')).toBe('true');
  expect(readModeFromProperties('instanceTunnel=0&charset=utf8')).toBe('false');
  expect(readModeFromProperties('')).toBe('');
  expect(readModeFromProperties('useSSL=true\nsslmode=require')).toBe('');
  expect(readModeFromProperties('use_instance_tunnel=')).toBe('');
  expect(readModeFromProperties(undefined as unknown as string)).toBe('');
});

test('request config applies the same defaults as the connection test', () => {
  expect(connectionConfigForRequest('dataworks', { ...defaultConfigForDbType('dataworks'), region: 'cn-hangzhou', database: 'proj', user: 'ak', password: 'sk' }))
    .toEqual({ host: 'cn-hangzhou', region: 'cn-hangzhou', database: 'proj', user: 'ak', password: 'sk', properties: '' });
  expect(connectionConfigForRequest('maxcompute', { ...defaultConfigForDbType('maxcompute'), host: ' ep ', database: ' proj ', user: ' ak ', password: ' sk ', use_env_credentials: true }))
    .toMatchObject({ host: 'ep', database: 'proj', user: '', password: '', use_env_credentials: true, endpoint_mode: 'public' });
  expect(connectionConfigForRequest('mysql', { ...defaultConfigForDbType('oracle'), port: '' })).toMatchObject({ host: 'localhost', port: '3306' });
  // 密码不裁剪空格
  expect(connectionConfigForRequest('mysql', { ...defaultConfigForDbType('mysql'), password: ' p w ' })).toMatchObject({ password: ' p w ' });
});

test('connections of the same type stay independent: saving one never touches another', () => {
  const first = entryFromSavedConnection(pgConnection({ id: 'db_pg_one', label: '报关库' }));
  const second = entryFromSavedConnection(pgConnection({ id: 'db_pg_two', label: '报表库', config: { ...pgConnection().config, database: 'report' } }));
  const sameTarget = entryFromSavedConnection(pgConnection({ id: 'db_pg_three', label: '只读副本' }));
  expect(new Set([first.id, second.id, sameTarget.id]).size).toBe(3);
  expect(newConnectionId()).not.toBe(newConnectionId());
  expect(newConnectionId()).toMatch(/^db_[0-9a-f]{32}$/);

  // 改第二路的密码并保存：只更新第二路
  const edited = updateDbConnectionEntry([first, second, sameTarget], second.id, (item) => ({
    ...item, config: { ...item.config, password: 'rotated' },
  }));
  expect(edited[1].saved?.config.password).toBe('pg-secret');
  expect(isDbConnectionDirty(edited[0])).toBe(false);
  expect(isDbConnectionDirty(edited[1])).toBe(true);
  expect(isDbConnectionTargetChanged(edited[1])).toBe(false);

  const savedSecond = { ...second.saved!, config: { ...second.saved!.config, password: 'rotated' } };
  const after = applySavedDbConnection(edited, savedSecond, { testedKey: connectionFingerprint('postgresql', edited[1].config) });
  expect(after[1].saved?.config.password).toBe('rotated');
  expect(after[1].config.password).toBe('rotated');
  expect(isDbConnectionDirty(after[1])).toBe(false);
  expect(after[0]).toBe(first);
  expect(after[2]).toBe(sameTarget);
  expect(savedDbConnectionsFromEntries(after).map((item) => item.id)).toEqual(['db_pg_one', 'db_pg_two', 'db_pg_three']);
});

test('a saved connection whose target changed is saved as a new connection and the original is left alone', () => {
  const origin = entryFromSavedConnection(odpsConnection());
  const untouched = entryFromSavedConnection(pgConnection());
  const edited = updateDbConnectionEntry([origin, untouched], origin.id, (item) => ({
    ...item, config: { ...item.config, database: 'proj_b' },
  }));
  expect(isDbConnectionTargetChanged(edited[0])).toBe(true);
  expect(connectionTargetKey('maxcompute', edited[0].config)).not.toBe(connectionTargetKey('maxcompute', origin.saved!.config));
  // Schema、Tunnel、密码属于同一路连接自己的高级参数，不算改目标
  const advanced = updateDbConnectionEntry([origin], origin.id, (item) => ({
    ...item, config: { ...item.config, schema: 'finance', tunnel_endpoint: 'http://dt2', password: 'new-secret', quota_name: 'q2' },
  }))[0];
  expect(isDbConnectionTargetChanged(advanced)).toBe(false);
  expect(isDbConnectionDirty(advanced)).toBe(true);

  const forked = normalizeSavedDbConnections([odpsConnection({ id: newConnectionId(), label: '连接二', config: { ...origin.saved!.config, database: 'proj_b' } })])[0];
  const after = applySavedDbConnection(edited, forked, { forkFromId: origin.id, testedKey: 'k' });
  expect(after.map((item) => item.id)).toEqual([origin.id, untouched.id, forked.id]);
  expect(after[0].saved).toEqual(origin.saved);
  expect(after[0].config.database).toBe('proj_a');
  expect(isDbConnectionDirty(after[0])).toBe(false);
  expect(after[2].saved?.config.database).toBe('proj_b');
  expect(after[2].testedKey).toBe('k');
  expect(after[2].config).toEqual(forked.config);
});

test('saving keeps input typed while the request was in flight', () => {
  const entry = entryFromSavedConnection(pgConnection());
  const keyAtRequest = connectionFormKey(entry);
  const saved = { ...entry.saved!, config: { ...entry.saved!.config, password: 'typed-before-request' } };
  const sameForm = applySavedDbConnection([entry], saved, { savedFormKey: keyAtRequest });
  expect(sameForm[0].config).toEqual(saved.config);

  const newer = updateDbConnectionEntry([entry], entry.id, (item) => ({ ...item, config: { ...item.config, password: 'typed-during-request' } }));
  const kept = applySavedDbConnection(newer, saved, { savedFormKey: keyAtRequest });
  expect(kept[0].saved?.config.password).toBe('typed-before-request');
  expect(kept[0].config.password).toBe('typed-during-request');
  expect(isDbConnectionDirty(kept[0])).toBe(true);
});

test('the reported bug: configure PostgreSQL, then MaxCompute, then return — PostgreSQL is unchanged', () => {
  let entries: DbConnectionEntry[] = [];
  const active = () => resolveActiveDbConnection(entries, 'db_pg')!;
  entries = [...entries, createDbConnectionEntry({ id: 'db_pg', label: '连接一', dbType: 'postgresql' })];
  entries = updateDbConnectionEntry(entries, 'db_pg', (item) => ({ ...item, config: { ...item.config, host: 'localhost', user: 'rfg', password: 'local-pass', database: 'cus' } }));
  const testedKey = connectionFingerprint('postgresql', active().config);
  entries = applySavedDbConnection(entries, pgConnection({ id: 'db_pg', label: '连接一', config: { ...active().config } }), { testedKey });

  // 第二路：另一种类型，参数从它自己的默认值开始
  entries = [...entries, createDbConnectionEntry({ id: 'db_odps', label: '连接二', dbType: 'maxcompute' })];
  expect(entries[1].config).toEqual(defaultConfigForDbType('maxcompute'));
  entries = updateDbConnectionEntry(entries, 'db_odps', (item) => ({ ...item, config: odpsConnection().config }));
  entries = applySavedDbConnection(entries, odpsConnection({ id: 'db_odps', label: '连接二' }));

  expect(entries[0]).toMatchObject({ label: '连接一', dbType: 'postgresql' });
  expect(entries[0].config).toMatchObject({ host: 'localhost', user: 'rfg', password: 'local-pass', database: 'cus', tunnel_endpoint: '', endpoint_mode: '' });
  expect(entries[0].saved?.config).toEqual(entries[0].config);
  expect(entries[1].config).toMatchObject({ host: 'http://service.vpc.maxcompute.aliyun.com/api', database: 'proj_a', schema: 'sales' });
  expect(savedDbConnectionsFromEntries(entries)).toHaveLength(2);
});

test('default names follow 连接一、连接二、连接三 even after earlier connections are renamed', () => {
  expect([1, 2, 3, 10, 11, 20, 21, 99].map(toChineseNumber)).toEqual(['一', '二', '三', '十', '十一', '二十', '二十一', '九十九']);
  expect(toChineseNumber(0)).toBe('0');
  expect(toChineseNumber(100)).toBe('100');
  expect(nextConnectionName([])).toBe('连接一');
  expect(nextConnectionName(['连接一'])).toBe('连接二');
  expect(nextConnectionName(['连接一', '连接二'])).toBe('连接三');
  // 第一路改了名，第二路仍然叫连接二
  expect(nextConnectionName([' 生产库 '])).toBe('连接二');
  expect(nextConnectionName(['连接一', ' 生产库 '])).toBe('连接三');
  expect(nextConnectionName(['连接一', '连接二', '报关库'])).toBe('连接四');
  // 中间一路被删掉或改了名，不回头复用更大的编号
  expect(nextConnectionName(['连接二', '连接三'])).toBe('连接四');
  expect(nextConnectionName(['连接十', '连接二'])).toBe('连接十一');
  // 默认名被别的地方占用时跳过
  expect(nextConnectionName(['连接一', '连接三'])).toBe('连接四');
  expect(nextConnectionName(['连接十一', '连接一'])).toBe('连接十二');
});

test('connection names cannot collide', () => {
  const entries = [entryFromSavedConnection(pgConnection({ label: '生产库' })), entryFromSavedConnection(odpsConnection({ label: 'MaxCompute 生产' }))];
  expect(findConnectionLabelConflict(entries, '生产库')?.id).toBe('db_pg_one');
  expect(findConnectionLabelConflict(entries, ' 生产库 ')?.id).toBe('db_pg_one');
  expect(findConnectionLabelConflict(entries, '生产库', 'db_pg_one')).toBeUndefined();
  expect(findConnectionLabelConflict(entries, '测试库')).toBeUndefined();
  expect(findConnectionLabelConflict(entries, '   ')).toBeUndefined();
});

test('unsaved changes can be undone; a connection that was never saved is simply removed', () => {
  const saved = updateDbConnectionEntry([entryFromSavedConnection(pgConnection())], 'db_pg_one', (item) => ({ ...item, config: { ...item.config, host: '10.9.9.9' } }));
  const reverted = revertDbConnectionEntry(saved, 'db_pg_one');
  expect(reverted[0].config.host).toBe('10.0.0.5');
  expect(isDbConnectionDirty(reverted[0])).toBe(false);

  const draft = [...reverted, createDbConnectionEntry({ id: 'db_draft', label: '连接二' })];
  expect(revertDbConnectionEntry(draft, 'db_draft')).toHaveLength(1);
  expect(revertDbConnectionEntry(draft, 'missing')).toHaveLength(2);
  expect(removeDbConnectionEntry(draft, 'db_pg_one').map((item) => item.id)).toEqual(['db_draft']);
  // 记着的连接被删除后退到第一路
  expect(resolveActiveDbConnection(draft, 'db_removed')?.id).toBe('db_pg_one');
  expect(resolveActiveDbConnection(draft, 'db_draft')?.id).toBe('db_draft');
  expect(resolveActiveDbConnection([], '')).toBeNull();
});

test('tested state belongs to the exact parameters that were tested', () => {
  let entry = entryFromSavedConnection(pgConnection());
  expect(entry.testedKey).toBeNull();
  const testedKey = connectionFingerprint('postgresql', entry.config);
  entry = { ...entry, testedKey };
  // 保存时裁掉的空格不算修改
  const trimmed = { ...entry.config, host: ' 10.0.0.5 ', database: 'cus ' };
  expect(connectionFingerprint('postgresql', trimmed)).toBe(testedKey);
  expect(connectionFingerprint('postgresql', { ...entry.config, password: 'other' })).not.toBe(testedKey);
  expect(connectionFingerprint('postgresql', { ...entry.config, database: 'cus2' })).not.toBe(testedKey);
  expect(connectionFingerprint('mysql', entry.config)).not.toBe(testedKey);
});

test('rebuilding the list from saved connections honours the form that was saved with it', () => {
  const saved = [pgConnection(), odpsConnection()];
  expect(buildDbConnectionEntries(saved)).toMatchObject({ activeId: 'db_pg_one' });

  const matched = buildDbConnectionEntries(saved, { dbType: 'maxcompute', config: odpsConnection().config });
  expect(matched.entries).toHaveLength(2);
  expect(matched.activeId).toBe('db_odps_one');

  const unmatched = buildDbConnectionEntries(saved, { dbType: 'postgresql', config: { host: 'localhost', user: 'rfg', password: 'p', database: 'cus' } });
  expect(unmatched.entries).toHaveLength(3);
  expect(unmatched.entries[2].saved).toBeNull();
  expect(unmatched.entries[2].config).toMatchObject({ host: 'localhost', user: 'rfg', database: 'cus' });
  expect(unmatched.entries[2].label).toBe('连接三');
  expect(unmatched.activeId).toBe(unmatched.entries[2].id);

  // 空表单（还没填库名）不产生连接
  expect(buildDbConnectionEntries(saved, { dbType: 'mysql', config: defaultConfigForDbType('mysql') })).toMatchObject({ activeId: 'db_pg_one' });
  expect(buildDbConnectionEntries([])).toEqual({ entries: [], activeId: '' });
});

test('saved connections are read back strictly', () => {
  const normalized = normalizeSavedDbConnections([
    pgConnection(),
    { id: 'db_none', dbType: 'mysql', config: { host: 'localhost' } },
    { dbType: 'odps', config: { host: 'ep', database: 'proj', user: '  ', password: 'kept-as-is  ' } },
    null,
    'text',
    pgConnection(),
    { dbType: 'gbase', config: { host: 'db.local', port: '5258', user: 'u', database: 'My.DB', jdbc_properties: 'useSSL=true', region_id: 'cn' } },
    { dbType: 'maxcompute', label: '环境变量凭据', config: { host: 'ep', database: 'proj', use_env_credentials: 'false' } },
  ]);
  expect(normalized.map((item) => [item.id, item.dbType, item.label])).toEqual([
    ['db_pg_one', 'postgresql', '报关库'],
    ['db_maxcompute_ep_default_user_proj', 'maxcompute', 'maxcompute@anonymous@ep:default/proj'],
    ['db_pg_one_6', 'postgresql', '报关库'],
    ['db_gbase_db_local_5258_u_my_db', 'gbase', 'gbase@u@db.local:5258/My.DB'],
    ['db_maxcompute_ep_default_user_proj_8', 'maxcompute', '环境变量凭据'],
  ]);
  // 用户名去掉空格，密码原样保留
  expect(normalized[1].config).toMatchObject({ user: '', password: 'kept-as-is  ' });
  expect(normalized[3].config).toMatchObject({ properties: 'useSSL=true', region: '' });
  expect(normalized[4].config.use_env_credentials).toBe(false);
  expect(normalizeSavedDbConnections('bad')).toEqual([]);
  expect(normalizeSavedDbConnections([pgConnection()])[0].label).toBe('报关库');
  expect(normalizeSavedDbConnections([{ ...odpsConnection(), label: '' }])[0].label)
    .toBe('maxcompute@LTAI5tExample@http://service.vpc.maxcompute.aliyun.com/api:default/proj_a');
});

test('saving updates the connection itself, or forks with a brand-new id when its target changed', () => {
  const pg = entryFromSavedConnection(pgConnection({ id: 'db_pg_one', label: '报关库' }));
  const odps = entryFromSavedConnection(odpsConnection({ id: 'db_odps_one', label: 'MaxCompute 生产' }));
  const report = entryFromSavedConnection(pgConnection({ id: 'db_pg_report', label: '报表库', config: { ...pgConnection().config, database: 'report' } }));
  const entries = [pg, odps, report];

  // 目标没变（只改密码）：更新自己这一条，名称保持不变
  const editedPassword = updateDbConnectionEntry(entries, pg.id, (item) => ({ ...item, config: { ...item.config, password: 'rotated' } }))[0];
  expect(planDbConnectionSave(entries, editedPassword)).toEqual({ connectionId: 'db_pg_one', forkFromId: '', label: '报关库', labelConflict: false });
  // 名称被清空时用默认名称（按其余连接的数量数下去）
  expect(planDbConnectionSave(entries, { ...editedPassword, label: '   ' })).toEqual({ connectionId: 'db_pg_one', forkFromId: '', label: '连接三', labelConflict: false });
  const renamed = { ...editedPassword, label: '  报关主库  ' };
  expect(planDbConnectionSave(entries, renamed)).toEqual({ connectionId: 'db_pg_one', forkFromId: '', label: '报关主库', labelConflict: false });
  expect(planDbConnectionSave(entries, { ...editedPassword, label: '报表库' })).toMatchObject({ connectionId: 'db_pg_one', forkFromId: '', labelConflict: true });

  // 目标变了：用全新的标识另存，原来那条的标识不会被拿去覆盖
  const moved = updateDbConnectionEntry(entries, pg.id, (item) => ({ ...item, config: { ...item.config, database: 'cus2' } }))[0];
  const fork = planDbConnectionSave(entries, moved);
  expect(fork.forkFromId).toBe('db_pg_one');
  expect(fork.connectionId).toMatch(/^db_[0-9a-f]{32}$/);
  expect(fork.connectionId).not.toBe('db_pg_one');
  expect(fork.connectionId).not.toBe(planDbConnectionSave(entries, moved).connectionId);
  expect(fork).toMatchObject({ label: '连接四', labelConflict: false });
  expect(planDbConnectionSave(entries, { ...moved, label: ' 报关备用库 ' })).toMatchObject({ forkFromId: 'db_pg_one', label: '报关备用库', labelConflict: false });
  // 另存时沿用原名算重名（原来那条还叫这个名字）；改成列表里已有的名字也不行
  expect(planDbConnectionSave(entries, { ...moved, label: ' 报关库 ' })).toMatchObject({ label: '连接四', labelConflict: false });
  expect(planDbConnectionSave(entries, { ...moved, label: '报表库' })).toMatchObject({ label: '报表库', labelConflict: true });

  // 还没保存过的连接：保存就是用它自己的标识新建
  const draft = createDbConnectionEntry({ id: 'db_draft', label: '', dbType: 'postgresql' });
  expect(planDbConnectionSave([...entries, draft], { ...draft, config: { ...draft.config, database: 'x' } }))
    .toEqual({ connectionId: 'db_draft', forkFromId: '', label: '连接四', labelConflict: false });
});
