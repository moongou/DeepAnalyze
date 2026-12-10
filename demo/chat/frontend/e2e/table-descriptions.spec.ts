import { expect, test, type Page } from '@playwright/test';

// 「表描述」页签的回归：选了文件会出现在待上传列表、整理进行中不能再次发起、粘贴文字、按业务名检索、
// 详情里的出处与确认、对不上物理表时的手动关联、手工新建、两个开关、导入坏文件时的提示。
// 表描述与表目录接口在测试里模拟，不连真实后端，也不调用模型。

const CONNECTION = {
  id: 'mc-1', label: 'maxcompute@cus', dbType: 'maxcompute',
  config: { host: 'http://mc.invalid/api', user: 'reader', password: 'secret', database: 'cus' },
};
const DECLARATION = {
  name: 'customs_declarations', business_name: '报关单表', aliases: [], summary: '报关金额统计的主表，一行是一票报关单。',
  grain: '一行代表一票报关单。', caliber: '金额类指标只统计 status 为 cleared（已结关）的报关单；USD 按 7.2 折成人民币。',
  caveats: 'total_value 按币种计价，不是人民币。', fields: [{ name: 'total_value', meaning: '成交总价', codes: '' }],
};
const BLACKLIST = {
  name: 'enterprise_blacklist', business_name: '黑名单企业', aliases: [], summary: '一行是一家被列入黑名单的企业。',
  grain: '一行是一家被列入黑名单的企业', caliber: '', caveats: '分析风险企业时要单独标注', fields: [],
};
const ITEM = {
  ...DECLARATION, id: 't-1', norm: 'customs_declarations', status: 'draft', origin: 'model', version: 1,
  created_at: '2026-12-10T22:00:00', updated_at: '2026-12-10T22:00:00', evidence_count: 3, document_count: 1,
  links: [{ source_id: 'mc-1', physical: 'customs_declarations', label: 'maxcompute@cus', manual: false }], linked: true,
};
const EVIDENCE = {
  document_id: 'd-1', filename: '报关数据表说明.docx', anchor: 'paragraph:4',
  quote: '金额类指标只统计 status 为 cleared（已结关）的报关单', context: '统计口径：金额类指标只统计 status 为 cleared（已结关）的报关单；pending 的不计入。',
};
const STATS = {
  success: true, model: 'parser-1',
  formats: ['.docx', '.xlsx', '.xls', '.et', '.csv', '.tsv', '.txt', '.md', '.html', '.htm', '.ofd'],
  limits: { file_bytes: 26214400, text_chars: 120000, files_per_batch: 20, chunk_chars: 6000 },
  stats: {
    documents: { ready: 0, organized: 1, failed: 0 }, tables: { draft: 2, confirmed: 0 }, fields: 7,
    enabled: true, confirmed_only: false, full_text_search: true,
  },
  job: null,
};

// 开发服务器首次编译较慢，机器负载高时页面要等一会儿才出来。
test.setTimeout(90_000);

type State = {
  tables: Array<Record<string, unknown>>;
  documents: Array<Record<string, unknown>>;
  settings: { enabled: boolean; confirmed_only: boolean };
  uploads: string[];
  pasted: Array<{ title: string; chars: number }>;
  organized: string[][];
  searches: string[];
  listQueries: string[];
  jobPolls: number;
  saved: Array<Record<string, unknown> | null>;
};

// 登录页不在这些用例的检查范围里。开发服务器在刚改完文件、机器负载高时偶尔不渲染登录按钮，刷新一次就好。
async function signIn(page: Page) {
  const button = page.getByRole('button', { name: '登录', exact: true });
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      await button.click({ timeout: 20_000 });
      return;
    } catch (error) {
      if (attempt === 2) throw error;
      await page.reload();
    }
  }
}

async function openTab(page: Page, withJob = false) {
  const state: State = {
    tables: [ITEM, { ...BLACKLIST, id: 't-2', norm: 'enterprise_blacklist', status: 'draft', origin: 'model', version: 1,
      created_at: '2026-12-10T22:00:00', updated_at: '2026-12-10T22:00:00', evidence_count: 1, document_count: 1, links: [], linked: false }],
    documents: [{ id: 'd-1', filename: '报关数据表说明.docx', status: 'organized', chars: 759, segments: 13, tables: 1, notes: [], dropped: {}, error: '', model: 'parser-1',
      created_at: '2026-12-10T22:00:00', updated_at: '2026-12-10T22:00:00' }],
    settings: { enabled: true, confirmed_only: false }, uploads: [], pasted: [], organized: [], searches: [], listQueries: [], jobPolls: 0, saved: [],
  };
  const running = (done: number, total: number) => ({
    id: 'job-1', status: done < total ? 'running' : 'done', total, done, current: done < total ? '报关数据表说明.docx' : '',
    error: '', model: 'parser-1', created_at: '2026-12-10T22:05:00',
    documents: state.organized.flat().map((id) => ({
      document_id: id, filename: id === 'd-2' ? '补充说明.txt' : '报关数据表说明.docx', status: 'done', chunks_done: 1, chunks_total: 1, tables: 1, dropped: {}, error: '',
    })),
  });

  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'table-descriptions-token', username: 'rfg', session_id: 'session_table_descriptions' } }));
  await page.route('**/v1/files**', route => route.fulfill({ json: { files: [] } }));
  await page.route('**/v1/config/databases**', route => route.fulfill({ json: { success: true, connections: [CONNECTION] } }));
  await page.route('**/v1/table-catalog/progress**', route => route.fulfill({ json: { ok: true, supported: true, source_label: 'maxcompute@cus', running: false, catalog_ready: true, progress: { total: 9, fields_known: 9, coverage: 1, failed: 0 } } }));
  await page.route('**/v1/table-catalog/search', async (route) => {
    const body = route.request().postDataJSON();
    state.searches.push(body.query);
    const names = ['customs_declarations', 'customs_declared_goods', 'enterprises'].filter((name) => name.includes(String(body.query).toLowerCase()));
    await route.fulfill({ json: { ok: true, total: names.length, offset: 0, limit: body.limit, items: names.map((name) => ({ name })) } });
  });
  await page.route('**/v1/table-descriptions/stats', async (route) => {
    await route.fulfill({ json: { ...STATS, stats: { ...STATS.stats, ...state.settings }, job: state.organized.length ? running(1, state.organized.flat().length) : null } });
  });
  await page.route('**/v1/table-descriptions/documents', async (route) => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: { documents: state.documents } });
      return;
    }
    // multipart 里每个文件一段；文件名可能是中文，按 UTF-8 解码后再找。
    const body = route.request().postDataBuffer()?.toString('utf8') ?? '';
    const names = [...body.matchAll(/filename="([^"]+)"/g)].map((match) => match[1]);
    state.uploads.push(...names);
    await route.fulfill({ json: { success: true, summary: { total: names.length, ok: names.length, failed: 0 },
      results: names.map((name, index) => ({ filename: name, ok: true, id: `d-${index + 10}`, duplicate: false, chars: 300 })) } });
  });
  await page.route('**/v1/table-descriptions/documents/text', async (route) => {
    const body = route.request().postDataJSON();
    state.pasted.push({ title: body.title, chars: String(body.text).length });
    await route.fulfill({ json: { success: true, document: { ...state.documents[0], id: 'd-2', filename: `${body.title}.txt`, status: 'ready', tables: 0 } } });
  });
  await page.route('**/v1/table-descriptions/organize', async (route) => {
    state.organized.push(route.request().postDataJSON().document_ids);
    await route.fulfill({ json: { success: true, job: running(0, state.organized.flat().length) } });
  });
  await page.route('**/v1/table-descriptions/jobs/**', async (route) => {
    state.jobPolls += 1;
    const total = state.organized.flat().length;
    await route.fulfill({ json: { success: true, job: running(state.jobPolls > 1 ? total : 0, total) } });
  });
  await page.route('**/v1/table-descriptions/tables**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const match = url.pathname.match(/\/tables\/([^/]+)(\/.*)?$/);
    const id = match ? decodeURIComponent(match[1]) : '';
    const action = match?.[2] || '';
    if (!id && request.method() === 'GET') {
      const query = (url.searchParams.get('q') || '').toLowerCase();
      state.listQueries.push(query);
      const status = url.searchParams.get('status') || '';
      const link = url.searchParams.get('link') || '';
      const items = state.tables.filter((item) => (!query || JSON.stringify(item).toLowerCase().includes(query))
        && (!status || item.status === status) && (!link || (link === 'unlinked') !== Boolean(item.linked)));
      await route.fulfill({ json: { success: true, total: items.length, items, offset: Number(url.searchParams.get('offset') || 0), limit: Number(url.searchParams.get('limit') || 50) } });
      return;
    }
    const table = state.tables.find((item) => item.id === id);
    if (request.method() === 'DELETE') {
      state.tables = state.tables.filter((item) => item.id !== id);
      await route.fulfill({ json: { success: true } });
      return;
    }
    if (!id && request.method() === 'POST') {
      const created = { ...request.postDataJSON(), id: 't-new', norm: '', status: 'confirmed', origin: 'manual', version: 1,
        created_at: '2026-12-10T22:10:00', updated_at: '2026-12-10T22:10:00', evidence_count: 0, document_count: 0,
        links: [{ source_id: 'mc-1', physical: 'risk_control_orders', label: 'maxcompute@cus', manual: false }], linked: true };
      state.tables.push(created);
      state.saved.push(request.postDataJSON());
      await route.fulfill({ json: { success: true, table: created } });
      return;
    }
    if (action === '/status' && table) {
      table.status = request.postDataJSON().status;
      table.version = Number(table.version) + 1;
    }
    if ((action === '/link' || action === '/unlink') && table) {
      const body = action === '/link' ? request.postDataJSON() : null;
      table.links = body ? [{ source_id: body.source_id, physical: body.physical, label: 'maxcompute@cus', manual: true }] : [];
      table.linked = Boolean(body);
    }
    if (!action && request.method() === 'PATCH' && table) {
      Object.assign(table, request.postDataJSON(), { status: 'confirmed' });
      state.saved.push(request.postDataJSON());
    }
    if (!table) {
      await route.fulfill({ status: 404, json: { detail: '没有找到这条表描述，可能已被删除。' } });
      return;
    }
    await route.fulfill({ json: { success: true, table: { ...table, evidence: table.id === 't-1' ? [EVIDENCE] : [], versions: [] } } });
  });
  await page.route('**/v1/table-descriptions/settings', async (route) => {
    state.settings = route.request().postDataJSON();
    await route.fulfill({ json: { success: true } });
  });
  await page.route('**/v1/table-descriptions/import', route => route.fulfill({ status: 400, json: { detail: '这不是表描述的导出文件。' } }));

  await page.goto('/');
  await signIn(page);
  await page.getByTitle('系统设置', { exact: true }).first().click();
  await page.getByRole('tab', { name: '数据字典', exact: true }).click();
  await page.getByRole('tab', { name: '表描述', exact: true }).click();
  await expect(page.getByText('整理模型：parser-1')).toBeVisible();
  if (!withJob) await expect(page.getByRole('button', { name: '打开表描述 customs_declarations' })).toBeVisible();
  return state;
}

test('chosen files are listed, sent together and organized; a running job blocks a second one', async ({ page }) => {
  const state = await openTab(page, true);
  await expect(page.getByRole('button', { name: '上传并整理', exact: true })).toBeDisabled();
  await page.locator('input[aria-label="资料文件"]').setInputFiles([
    { name: '报关数据表说明.docx', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', buffer: Buffer.from('docx-1') },
    { name: '企业表字段字典.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from('xlsx-1') },
  ]);
  // 选完文件就列出来（曾经因为清空输入框太早，一个文件都没列出来）
  const picked = page.locator('section[aria-label="添加资料"] li');
  await expect(picked).toHaveCount(2);
  await expect(picked.first()).toContainText('报关数据表说明.docx');
  await expect(picked.last()).toContainText('企业表字段字典.xlsx');
  await page.getByRole('button', { name: '移除 企业表字段字典.xlsx' }).click();
  await expect(picked).toHaveCount(1);
  await page.getByRole('button', { name: '上传并整理', exact: true }).click();
  await expect.poll(() => state.uploads).toEqual(['报关数据表说明.docx']);
  await expect.poll(() => state.organized).toEqual([['d-10']]);
  const job = page.locator('[aria-label="整理进度"]');
  await expect(job).toContainText('整理进度 · 整理中');
  await expect(job).toContainText('整理进行中，结束后才能再次发起');
  await expect(page.getByRole('button', { name: '保存为资料并整理', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: '重新整理', exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: '停止', exact: true })).toBeVisible();
  // 第二次轮询拿到“已完成”：按钮恢复，可以重新整理
  await expect(job).toContainText('整理进度 · 已完成');
  await expect(page.getByRole('button', { name: '保存为资料并整理', exact: true })).toBeDisabled(); // 还没粘贴文字
  await page.getByLabel('粘贴资料的标题').fill('补充说明');
  await page.getByLabel('粘贴的资料').fill('manifests 舱单表：一行是一份舱单。');
  await expect(page.getByRole('button', { name: '保存为资料并整理', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: '保存为资料并整理', exact: true }).click();
  await expect.poll(() => state.pasted).toEqual([{ title: '补充说明', chars: 22 }]);
  await expect(page.getByLabel('粘贴的资料')).toHaveValue('');
});

test('the list searches and filters, and the detail shows evidence that can be confirmed', async ({ page }) => {
  const state = await openTab(page);
  const list = page.locator('[aria-label="表描述列表"]');
  await expect(list.getByRole('button', { name: /^打开表描述/ })).toHaveCount(2);
  await expect(list).toContainText('未对应到物理表');
  await expect(list).toContainText('maxcompute@cus › customs_declarations');
  await page.getByLabel('检索表描述').fill('黑名单');
  await expect.poll(() => state.listQueries.at(-1)).toBe('黑名单');
  await expect(list.getByRole('button', { name: /^打开表描述/ })).toHaveCount(1);
  await expect(list.getByRole('button', { name: '打开表描述 enterprise_blacklist' })).toBeVisible();
  await page.getByLabel('检索表描述').fill('');
  await page.getByLabel('按状态筛选').click();
  await page.getByRole('option', { name: '已确认', exact: true }).click();
  await expect(list.getByText('没有符合条件的表描述。')).toBeVisible();
  await page.getByLabel('按状态筛选').click();
  await page.getByRole('option', { name: '全部状态', exact: true }).click();
  await expect(list.getByRole('button', { name: /^打开表描述/ })).toHaveCount(2);

  await list.getByRole('button', { name: '打开表描述 customs_declarations' }).click();
  const editor = page.locator('[aria-label="表描述详情"]');
  await expect(editor).toBeVisible();
  await expect(editor.getByLabel('口径')).toHaveValue(DECLARATION.caliber);
  await expect(editor.getByLabel('第 1 个字段名')).toHaveValue('total_value');
  // 详情头部的出处数量（接口没给数量时按出处列表数）
  await expect(editor.getByText(/出处 \d+ 处 · 更新于/)).toBeVisible();
  await expect(editor.getByText(/出处 undefined/)).toHaveCount(0);
  await editor.locator('div.border-t').filter({ hasText: '出处（' }).locator('ul > li > button').first().click();
  await expect(editor.getByText(EVIDENCE.context)).toBeVisible();
  await editor.getByRole('button', { name: '确认', exact: true }).click();
  await expect(editor.getByRole('button', { name: '撤销确认', exact: true })).toBeVisible();
  await expect.poll(() => state.tables[0].status).toBe('confirmed');
  await editor.getByRole('button', { name: '撤销确认', exact: true }).click();
  await expect(editor.getByRole('button', { name: '确认', exact: true })).toBeVisible();
  await editor.getByLabel('口径').fill('金额只统计已结关的报关单，统一折成人民币。');
  await editor.getByRole('button', { name: '保存（记为已确认）', exact: true }).click();
  await expect.poll(() => state.saved.at(-1)?.caliber).toBe('金额只统计已结关的报关单，统一折成人民币。');
  await editor.getByRole('button', { name: '关闭', exact: true }).click();
  await expect(editor).toHaveCount(0);
});

test('a description with no matching physical table can be linked by hand, and a manual one is confirmed at once', async ({ page }) => {
  const state = await openTab(page);
  await page.getByRole('button', { name: '打开表描述 enterprise_blacklist', exact: true }).click();
  const editor = page.locator('[aria-label="表描述详情"]');
  await expect(editor.getByText(/还没有对应到任何已保存的数据源/)).toBeVisible();
  // 默认选中建了表目录的数据源（列表里第一路是非 MaxCompute 的连接时也这样）
  await expect(editor.getByLabel('关联到数据源')).toContainText('maxcompute@cus');
  await expect(editor.getByRole('button', { name: '关联', exact: true })).toBeDisabled();
  await editor.getByLabel('物理表名').fill('enter');
  await expect.poll(() => state.searches.includes('enter')).toBe(true);
  await expect(page.locator('#table-description-physical-suggestions option')).toHaveCount(1);
  await editor.getByRole('button', { name: '关联', exact: true }).click();
  await expect(editor.getByText('人工关联')).toBeVisible();
  await expect.poll(() => (state.tables[1].links as Array<{ physical: string }>)[0].physical).toBe('enter');
  await editor.getByRole('button', { name: '取消关联' }).click();
  await expect(editor.getByText(/还没有对应到任何已保存的数据源/)).toBeVisible();

  await page.getByRole('button', { name: '手工新建表描述' }).click();
  await expect(editor.getByText('新表描述')).toBeVisible();
  await expect(editor.getByRole('button', { name: '关联', exact: true })).toBeDisabled(); // 没保存前不能关联
  await expect(editor.getByRole('button', { name: '新建（记为已确认）', exact: true })).toBeDisabled();
  await editor.getByLabel('表名', { exact: true }).fill('risk_control_orders');
  await editor.getByLabel('业务名').fill('风控指令表');
  await editor.getByLabel('粒度').fill('一行是一条风控指令');
  await editor.getByRole('button', { name: '新建（记为已确认）', exact: true }).click();
  await expect(editor.getByRole('button', { name: '撤销确认', exact: true })).toBeVisible();
  expect(state.saved.at(-1)).toMatchObject({ name: 'risk_control_orders', business_name: '风控指令表', grain: '一行是一条风控指令', aliases: [] });
});

test('the two switches are saved together, and a bad import file is reported', async ({ page }) => {
  const state = await openTab(page);
  await expect(page.getByLabel('在分析中使用')).toBeChecked();
  await expect(page.getByLabel('仅使用已确认的表描述')).not.toBeChecked();
  await page.getByLabel('仅使用已确认的表描述').click();
  await expect.poll(() => state.settings).toEqual({ enabled: true, confirmed_only: true });
  await page.getByLabel('在分析中使用').click();
  await expect.poll(() => state.settings).toEqual({ enabled: false, confirmed_only: true });
  await expect(page.getByLabel('在分析中使用')).not.toBeChecked();

  await page.locator('input[aria-label="导入文件"]').setInputFiles({ name: '坏文件.json', mimeType: 'application/json', buffer: Buffer.from('{"不是":"导出文件"}') });
  await expect(page.getByText('这不是表描述的导出文件。')).toBeVisible();
  await page.getByLabel('关闭提示').click();
  await expect(page.getByText('这不是表描述的导出文件。')).toHaveCount(0);
});

test('a backend that has not loaded the feature yet is explained instead of showing Not Found', async ({ page }) => {
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'table-descriptions-token', username: 'rfg', session_id: 'session_table_descriptions' } }));
  await page.route('**/v1/files**', route => route.fulfill({ json: { files: [] } }));
  await page.route('**/v1/config/databases**', route => route.fulfill({ json: { success: true, connections: [CONNECTION] } }));
  await page.route('**/v1/table-descriptions/**', route => route.fulfill({ status: 404, json: { detail: 'Not Found' } }));
  await page.goto('/');
  await signIn(page);
  await page.getByTitle('系统设置', { exact: true }).first().click();
  await page.getByRole('tab', { name: '数据字典', exact: true }).click();
  await page.getByRole('tab', { name: '表描述', exact: true }).click();
  await expect(page.getByText('后端还没有加载「表描述」功能：请先重新启动后端服务，再刷新页面。')).toBeVisible();
  await expect(page.getByText('Not Found')).toHaveCount(0);
});
