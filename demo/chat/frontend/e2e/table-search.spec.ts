import { expect, test, type Page } from '@playwright/test';

// 数据表检索页的回归：边输入边查、快捷按钮拼出的写法、写法有误时的提示、展开全部字段；
// 以及“数据库设置”里浏览表名时每页数量可选。表目录与数据库接口在测试里模拟，不连任何真实数据库。

const CONNECTION = {
  id: 'mc-1', label: 'maxcompute@cus', dbType: 'maxcompute',
  config: { host: 'http://mc.invalid/api', user: 'reader', password: 'secret', database: 'cus' },
};
const FIELDS = Array.from({ length: 19 }, (_, index) => ({ name: `col_${index}`, type: 'string', comment: index === 0 ? '报关单号' : '' }));
const TABLES = [
  { name: 'customs_declarations', comment: '报关单表头', subject: 'customs', column_count: 16, fields_known: true,
    matches: [{ term: '报关单', fields: ['declaration_no', 'declaration_date'] }, { term: '企业', fields: ['company_name'] }] },
  { name: 'enterprises', comment: '企业信息', subject: 'enterprise', column_count: 13, fields_known: true,
    matches: [{ term: '企业', fields: ['company_name', 'annual_declaration_volume'] }] },
];
const chip = (page: Page, name: string) => page.getByRole('button', { name, exact: true });

// 开发服务器首次编译较慢，机器负载高时页面要等一会儿才出来。
test.setTimeout(90_000);

function searchAnswer(body: { query: string; offset: number; limit: number }) {
  if (/并且$|或者$/.test(body.query.trim())) {
    return { ok: false, error: '检索条件不完整：运算符后面缺少检索词', total: 0, offset: body.offset, limit: body.limit, items: [] };
  }
  return {
    ok: true, total: TABLES.length, offset: body.offset, limit: body.limit,
    parsed: body.query.split(' 并且 ').map((word) => `含 ${word}`).join(' 并且 '), items: TABLES,
  };
}

async function openSettings(page: Page) {
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'table-search-token', username: 'rfg', session_id: 'session_table_search' } }));
  await page.route('**/v1/files**', route => route.fulfill({ json: { files: [] } }));
  await page.route('**/v1/config/databases**', route => route.fulfill({ json: { success: true, connections: [CONNECTION] } }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByTitle('系统设置', { exact: true }).first().click();
}

async function openTableSearch(
  page: Page,
  options: { progress?: () => unknown; answer?: (body: { query: string; offset: number; limit: number }) => unknown; statusText?: RegExp } = {},
) {
  const searches: Array<{ query: string; offset: number; limit: number; expand: boolean }> = [];
  await openSettings(page);
  await page.route('**/v1/table-catalog/progress**', route => route.fulfill({
    json: options.progress ? options.progress() : {
      ok: true, supported: true, source_label: 'maxcompute@cus', running: false, catalog_ready: true,
      progress: { total: 9, fields_known: 9, coverage: 1, failed: 0 },
    },
  }));
  await page.route('**/v1/table-catalog/search', async (route) => {
    const body = route.request().postDataJSON();
    searches.push(body);
    await route.fulfill({ json: (options.answer ?? searchAnswer)(body) });
  });
  await page.route('**/v1/table-catalog/describe', async (route) => {
    const body = route.request().postDataJSON();
    await route.fulfill({ json: { ok: true, name: body.name, comment: '报关单表头', column_count: FIELDS.length, partition_keys: [], columns: FIELDS } });
  });
  await page.getByRole('tab', { name: '数据字典', exact: true }).click();
  await page.getByRole('tab', { name: '数据表检索', exact: true }).click();
  await expect(page.getByText(options.statusText ?? /共 9 张表/).first()).toBeVisible();
  return searches;
}

test('results follow the typing, and only a confirmed search is kept under recent searches', async ({ page }) => {
  const searches = await openTableSearch(page);
  const input = page.getByLabel('数据表检索式');
  await input.fill('报关单');
  await expect(page.getByText('共命中 2 张表')).toBeVisible();  // 没有按回车
  expect(searches.map((item) => item.query)).toEqual(['报关单']);
  await expect(chip(page, '报关单')).toHaveCount(0);
  await input.press('Enter');
  await expect(chip(page, '报关单')).toBeVisible();
  await expect(page.locator('li span.font-mono', { hasText: 'declaration_no' }).first()).toBeVisible();
});

test('quick buttons build the query around the caret without doubling anything', async ({ page }) => {
  await openTableSearch(page);
  const input = page.getByLabel('数据表检索式');
  await input.fill('declaration_no');
  await chip(page, '字段:').click();
  await expect(input).toHaveValue('字段:declaration_no');
  await input.type('x');
  await expect(input).toHaveValue('字段:declaration_nox');
  await input.fill('舱单');
  await chip(page, '或者').click();
  await expect(input).toHaveValue('舱单 或者 ');
  await input.fill('risk');
  await chip(page, '排除 -').click();
  await chip(page, '表:').click();
  await expect(input).toHaveValue('-表:risk');
  await chip(page, '字段:').click();
  await expect(input).toHaveValue('-字段:risk');
  await chip(page, '排除 -').click();
  await expect(input).toHaveValue('-字段:risk');
  await input.fill('risk');
  await chip(page, '表:').click();
  await chip(page, '排除 -').click();
  await chip(page, '排除 -').click();
  await chip(page, '表:').click();
  await expect(input).toHaveValue('-表:risk');
  await input.fill('报关单 并且');
  await chip(page, '字段:').click();
  await expect(input).toHaveValue('报关单 并且 字段:');
  await input.fill('舱单');
  await chip(page, '( )').click();
  await expect(input).toHaveValue('(舱单)');
  await input.fill('舱单 或者 查验');
  await input.press('Home');
  await page.keyboard.down('Shift');
  await input.press('End');
  await page.keyboard.up('Shift');
  await chip(page, '( )').click();
  await expect(input).toHaveValue('(舱单 或者 查验)');
});

test('an unfinished query explains what is wrong, and a table can be expanded to all its fields', async ({ page }) => {
  await openTableSearch(page);
  const input = page.getByLabel('数据表检索式');
  await input.fill('报关单并且');
  await input.press('Enter');
  await expect(page.getByText('检索条件不完整：运算符后面缺少检索词')).toBeVisible();
  await input.fill('报关单 并且 企业');
  await input.press('Enter');
  await expect(page.getByText('理解为：含 报关单 并且 含 企业').first()).toBeVisible();
  await page.locator('button[aria-label="展开全部字段"]').first().click();
  await expect(page.getByText('共 19 个字段').first()).toBeVisible();
  await expect(page.locator('li tbody tr')).toHaveCount(19);
});

test('browsing table names sends the chosen page size and pages by it', async ({ page }) => {
  const pages: Array<{ query: string; offset: number; limit: number }> = [];
  await openSettings(page);
  await page.route('**/v1/database/test', route => route.fulfill({ json: { success: true, query_ok: true, metadata_readable: true, table_count: 9, message: '连接成功' } }));
  await page.route('**/v1/database/tables', async (route) => {
    const body = route.request().postDataJSON();
    pages.push({ query: body.query, offset: body.offset, limit: body.limit });
    await route.fulfill({ json: {
      success: true, tables: Array.from({ length: Math.min(body.limit, 9) }, (_, index) => ({ name: `t${index}`, display_name: `t${index}` })),
      total_available: 20000, total_matched: 1200, offset: body.offset, limit: body.limit, has_more: body.offset + body.limit < 1200,
    } });
  });
  await page.getByRole('tab', { name: '数据库设置', exact: true }).click();
  await page.locator('div[role="button"][aria-pressed]').filter({ hasText: 'maxcompute@cus' }).click();
  await page.getByRole('button', { name: '测试连接' }).click();
  await expect(page.getByRole('heading', { name: '已连接的实际物理表' })).toBeVisible();
  const pageSize = page.getByLabel('每页表数');
  await expect(pageSize).toHaveValue('200');
  await expect.poll(() => pages.at(-1)).toMatchObject({ query: '', offset: 0, limit: 200 });
  await pageSize.selectOption('500');
  await expect.poll(() => pages.at(-1)?.limit).toBe(500);
  await page.getByRole('button', { name: '下一页' }).click();
  await expect.poll(() => pages.at(-1)).toMatchObject({ offset: 500, limit: 500 });
  await page.getByLabel('筛选 MaxCompute 实际物理表').fill('decl_no');
  await page.getByLabel('筛选 MaxCompute 实际物理表').press('Enter');
  await expect.poll(() => pages.at(-1)).toMatchObject({ query: 'decl_no', offset: 0, limit: 500 });
});

test('while the catalog is still filling, results say so and refresh once it completes', async ({ page }) => {
  // 两万张表的项目刚打开时字段名还没读全：结果要说明只覆盖已读到的表，补齐结束后自动重查。
  let complete = false;
  const progress = () => (complete
    ? { ok: true, supported: true, source_label: 'maxcompute@cus', running: false, catalog_ready: true, progress: { total: 20000, fields_known: 20000, coverage: 1, failed: 0 } }
    : { ok: true, supported: true, source_label: 'maxcompute@cus', running: true, catalog_ready: true, progress: { total: 20000, fields_known: 1200, coverage: 0.06, failed: 0 } });
  const searches = await openTableSearch(page, {
    progress,
    statusText: /共 20000 张表/,
    answer: (body) => (complete ? searchAnswer(body) : {
      ok: true, total: 1, offset: body.offset, limit: body.limit, parsed: `含 ${body.query}`, items: [TABLES[0]],
      progress: { total: 20000, fields_known: 1200, coverage: 0.06 },
    }),
  });
  const input = page.getByLabel('数据表检索式');
  await input.fill('报关单');
  await input.press('Enter');
  await expect(page.getByText(/表目录还在补齐：字段名已知 1200 \/ 20000 张/)).toBeVisible();
  await expect(page.getByText('共命中 1 张表')).toBeVisible();
  const before = searches.length;
  complete = true;
  await expect(page.getByText('共命中 2 张表')).toBeVisible({ timeout: 12000 });  // 进度轮询发现补齐结束后自动重查
  expect(searches.length).toBeGreaterThan(before);
  await expect(page.getByText(/表目录还在补齐/)).toHaveCount(0);
});
