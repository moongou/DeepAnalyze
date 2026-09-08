import { expect, test, type Page } from '@playwright/test';

async function openSettings(page: Page) {
  await page.addInitScript(() => localStorage.setItem('deepanalyze.authToken', 'knowledge-token'));
  await page.goto('/e2e/knowledge-management');
}

async function openRealSettings(page: Page) {
  await page.route('**/auth/login', route => route.fulfill({ json: { access_token: 'knowledge-token', username: 'rfg', session_id: 'session_knowledge_ui' } }));
  await page.route('**/v1/files**', route => route.fulfill({ json: { files: [] } }));
  await page.goto('/');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByTitle('系统设置', { exact: true }).first().click();
}

test('dictionary navigates authoritative source/table/fields and sends scoped exact search', async ({ page }) => {
  let lastSearch: URLSearchParams | undefined;
  await page.route('**/v1/confirmed-dictionary/**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer knowledge-token');
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/sources')) return route.fulfill({ json: { sources: [{source_id: 'db', source_label: '业务数据库', table_count: 1, column_count: 1, refreshed_at: '2026-09-08'}] } });
    if (url.pathname.endsWith('/tables')) { lastSearch = url.searchParams; return route.fulfill({ json: { total: 1, items: [{ table_name: 'base_data.TRADE', chinese_name: '贸易明细', column_count: 1, conflict_count: 0 }] } }); }
    if (url.pathname.endsWith('/fields')) return route.fulfill({ json: { total: 1, items: [{ field_name: 'TRADE_CODE', data_type: 'VARCHAR', data_length: 18, chinese_name: '贸易代码', description: '原始代码含前导零', code_values: '001=一般贸易', provenance: [{filename: '代码表.xlsx', sheet_name: '字段', row_number: 7}], conflicts: [] }] } });
    return route.fulfill({ json: {success: true} });
  });
  await openRealSettings(page);
  await page.getByRole('tab', {name: '数据字典', exact:true}).click();
  await page.getByRole('tab', {name: '已确认数据字典'}).click();
  await expect(page.getByRole('button', {name: /base_data.TRADE/})).toBeVisible();
  await page.locator('summary').filter({hasText:'TRADE_CODE'}).click();
  await expect(page.getByText('001=一般贸易', {exact: true})).toBeVisible();
  await expect(page.getByText('代码表.xlsx', {exact: false})).toBeVisible();
  await page.getByLabel('字典查询字段').selectOption('code_values');
  await page.getByLabel('字典匹配方式').selectOption('exact');
  await page.getByLabel('字典查询内容').fill('001=一般贸易');
  await page.getByRole('button', {name: '查询', exact:true}).click();
  await expect.poll(() => lastSearch?.get('q')).toBe('001=一般贸易');
  expect(lastSearch?.get('field')).toBe('code_values');
  expect(lastSearch?.get('match')).toBe('exact');
});

test('manual tactic creation, versioned editing and publishing use authenticated contracts', async ({ page }) => {
  let nodes: any[] = [];
  const updates: any[] = [];
  await page.route('**/v1/tactics/**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer knowledge-token');
    const url = new URL(route.request().url()), method = route.request().method();
    if (url.pathname.endsWith('/sources')) return route.fulfill({json:{items:[]}});
    if (url.pathname.endsWith('/nodes') && method === 'GET') return route.fulfill({json:{items:nodes}});
    if (url.pathname.endsWith('/nodes') && method === 'POST') {
      nodes = [{...route.request().postDataJSON(), id:'t1', status:'draft', version:1, created_at:'2026-09-08', updated_at:'2026-09-08'}];
      return route.fulfill({json:nodes[0]});
    }
    if (url.pathname.endsWith('/nodes/t1') && method === 'PATCH') {
      const body = route.request().postDataJSON(); updates.push(body);
      if ('kind' in body || body.version !== nodes[0].version) return route.fulfill({status:422,json:{detail:'invalid version/update shape'}});
      nodes = [{...nodes[0],...body,version:nodes[0].version+1,status:'draft'}];
      return route.fulfill({json:nodes[0]});
    }
    if (url.pathname.endsWith('/history')) return route.fulfill({json:{items:[{node_id:'t1',version:1,action:'update',payload:{...nodes[0],content:'HISTORIC_COUNTEREVIDENCE',version:1},created_at:'2026-09-08'}]}});
    if (url.pathname.endsWith('/publish')) { nodes = [{...nodes[0],status:'published'}]; return route.fulfill({json:nodes[0]}); }
    return route.fulfill({status:404,json:{detail:'unexpected route'}});
  });
  await openRealSettings(page);
  await page.getByRole('tab', {name:'战法生成', exact:true}).click();
  await page.getByRole('button', {name:'手动新建战法'}).click();
  await page.getByLabel('战法名称', {exact:true}).fill('持续低价风险分析');
  await page.getByRole('button', {name:'保存草稿', exact:true}).click();
  await expect(page.getByRole('button', {name:'审核并发布'})).toBeEnabled();
  await page.getByLabel('分析方法与推理内容（Markdown）').fill('## 适用范围\n可比商品。\n## 反证\n排除规格及币种差异。');
  await expect(page.getByRole('button', {name:'审核并发布'})).toBeDisabled();
  await page.getByRole('button', {name:'保存草稿', exact:true}).click();
  await expect.poll(() => updates.length).toBe(1);
  expect(updates[0].version).toBe(1);
  expect(updates[0]).not.toHaveProperty('kind');
  await page.getByRole('button', {name:'审核并发布'}).click();
  await expect(page.getByText('已发布，相关分析将检索并参考此战法的方法。')).toBeVisible();
  await page.getByRole('button', {name:'版本记录'}).click();
  await page.locator('summary').filter({hasText:'历史版本'}).click();
  await page.locator('summary').filter({hasText:'v1 ·'}).click();
  await page.getByRole('button', {name:'以此内容恢复为待保存草稿'}).click();
  await expect(page.getByLabel('分析方法与推理内容（Markdown）')).toHaveValue('HISTORIC_COUNTEREVIDENCE');
});

test('article learning uploads multiple sources, polls draft and previews authenticated original', async ({ page }) => {
  const sources = [{id:'s1',filename:'价格报告.pdf'}, {id:'s2',filename:'补充论证.docx'}];
  let uploaded = false, polls = 0, previewPolls = 0, generated = false;
  await page.route('**/v1/tactics/**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer knowledge-token');
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/nodes')) return route.fulfill({json:{items:generated ? [{id:'learned',title:'价格研判方法',kind:'tactic',parent_id:null,status:'draft',content:'## 反证\n规格差异核实',source_ids:['s1','s2'],version:1}] : []}});
    if (url.pathname.endsWith('/sources')) {
      if (route.request().method() === 'POST') { uploaded = true; const body = route.request().postDataBuffer()!.toString(); expect(body.match(/name="files"/g)).toHaveLength(2); }
      return route.fulfill({json:{items:uploaded ? sources : []}});
    }
    if (url.pathname.endsWith('/generate')) { expect(route.request().postDataJSON().source_ids).toEqual(['s1','s2']); return route.fulfill({status:202,json:{job_id:'j1'}}); }
    if (url.pathname.endsWith('/jobs/j1')) { polls++; generated = polls > 1; return route.fulfill({json:{id:'j1',status:generated ? 'completed':'running',node_id:generated ? 'learned':null,progress:'提炼正反验证'}}); }
    if (url.pathname.endsWith('/s1/preview')) { previewPolls++; return previewPolls === 1 ? route.fulfill({status:202,json:{retry_after:2}}) : route.fulfill({contentType:'application/pdf',body:'%PDF-1.4\n%%EOF'}); }
    if (url.pathname.endsWith('/s1/file')) return route.fulfill({contentType:'application/pdf',body:'%PDF-1.4\n%%EOF'});
    return route.fulfill({status:404,json:{detail:'unexpected route'}});
  });
  await openSettings(page);
  await page.getByRole('button', {name:'战法生成',exact:true}).click();
  await page.getByRole('button', {name:'从文章生成'}).click();
  await page.getByLabel('生成战法名称').fill('价格研判方法');
  await page.getByLabel('上传学习文章').setInputFiles([{name:'价格报告.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF')},{name:'补充论证.docx',mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer:Buffer.from('PK')}]);
  await expect(page.getByText('已上传 2 篇文章，可开始提炼战法。')).toBeVisible();
  await page.getByRole('button', {name:'阅读并生成战法草稿'}).click();
  await expect(page.getByText('学习完成，草稿待审核')).toBeVisible();
  await page.getByRole('button', {name:'价格研判方法 草稿'}).click();
  await page.getByRole('button', {name:'价格报告.pdf · 查看原文'}).click();
  await expect(page.locator('iframe[title="价格报告.pdf 来源预览"]')).toHaveAttribute('src', /^blob:/);
  const download = page.waitForEvent('download');
  await page.getByRole('button', {name:'下载来源原文'}).click();
  expect((await download).suggestedFilename()).toBe('价格报告.pdf');
});

test('switching account aborts late responses and clears source articles and drafts', async ({ page }) => {
  let firstRead = false;
  await page.route('**/v1/tactics/**', async route => {
    const old = route.request().headers().authorization === 'Bearer knowledge-token';
    if (old) { firstRead = true; await new Promise(resolve => setTimeout(resolve, 1500)); }
    if (route.request().url().endsWith('/nodes')) return route.fulfill({json:{items:old ? [{id:'secret',parent_id:null,kind:'tactic',title:'OLD_PRIVATE_TACTIC',content:'private',status:'draft',source_ids:[],version:1}] : []}});
    return route.fulfill({json:{items:old ? [{id:'secret-source',filename:'OLD_PRIVATE_SOURCE.pdf'}] : []}});
  });
  await openSettings(page);
  await page.getByRole('button', {name:'战法生成',exact:true}).click();
  await expect.poll(() => firstRead).toBe(true);
  await page.getByRole('button', {name:'切换测试账户'}).click();
  await page.waitForTimeout(1800);
  await expect(page.getByText('OLD_PRIVATE_TACTIC')).toHaveCount(0);
  await page.getByRole('button', {name:'从文章生成'}).click();
  await expect(page.getByText('OLD_PRIVATE_SOURCE.pdf')).toHaveCount(0);
});

test('portable archive import and selected export keep authentication and explicit errors', async ({ page }) => {
  let imported = false, failFirst = true, selectedExport = '';
  await page.route('**/v1/tactics/**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer knowledge-token');
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/nodes')) return route.fulfill({json:{items:imported ? [{id:'imported',kind:'tactic',parent_id:null,title:'导入战法',content:'## 验证\n重新校验',source_ids:[],version:1,status:'draft'}]:[]}});
    if (url.pathname.endsWith('/sources')) return route.fulfill({json:{items:[]}});
    if (url.pathname.endsWith('/import')) {
      expect(route.request().postDataBuffer()!.toString()).toContain('name="file"');
      if (failFirst) { failFirst = false; return route.fulfill({status:400,json:{detail:'备份校验未通过，请检查文件。'}}); }
      imported = true; return route.fulfill({json:{imported_nodes:1,imported_sources:0}});
    }
    if (url.pathname.endsWith('/export')) { selectedExport = url.searchParams.get('node_id') || ''; return route.fulfill({contentType:'application/zip',body:'PK'}); }
    return route.fulfill({status:404,json:{detail:'unexpected route'}});
  });
  await openSettings(page);
  await page.getByRole('button', {name:'战法生成',exact:true}).click();
  const archive = {name:'备份.zip',mimeType:'application/zip',buffer:Buffer.from('PK')};
  await page.getByLabel('导入战法备份').setInputFiles(archive);
  await expect(page.getByText('备份校验未通过，请检查文件。')).toBeVisible();
  await page.getByLabel('导入战法备份').setInputFiles(archive);
  await expect(page.getByText('已导入 1 项目录/战法及 0 篇来源文章。')).toBeVisible();
  await page.getByRole('button', {name:'导入战法 草稿'}).click();
  const download = page.waitForEvent('download');
  await page.getByRole('button', {name:'导出选中'}).click();
  expect((await download).suggestedFilename()).toBe('导入战法_战法备份.zip');
  expect(selectedExport).toBe('imported');
});

test('a removed saved learning job stops polling and permits a new learning task', async ({ page }) => {
  let removedPolls = 0;
  await page.addInitScript(() => localStorage.setItem('deepanalyze.tactics.job.rfg', 'removed-job'));
  await page.route('**/v1/tactics/**', async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/nodes')) return route.fulfill({json:{items:[]}});
    if (url.pathname.endsWith('/sources')) return route.fulfill({json:{items:[{id:'source',filename:'方法.pdf'}]}});
    if (url.pathname.endsWith('/jobs/removed-job')) { removedPolls++; return route.fulfill({status:404,json:{detail:'任务不存在'}}); }
    if (url.pathname.endsWith('/generate')) return route.fulfill({status:202,json:{job_id:'new-job'}});
    if (url.pathname.endsWith('/jobs/new-job')) return route.fulfill({json:{id:'new-job',status:'running',progress:'开始学习'}});
    return route.fulfill({status:404,json:{detail:'unexpected route'}});
  });
  await openSettings(page);
  await page.getByRole('button', {name:'战法生成',exact:true}).click();
  await expect(page.locator('p[role=alert]')).toContainText('历史学习任务已不存在');
  expect(await page.evaluate(() => localStorage.getItem('deepanalyze.tactics.job.rfg'))).toBeNull();
  await page.getByRole('button', {name:'从文章生成'}).click();
  await page.getByLabel('生成战法名称').fill('重新学习');
  await page.getByRole('checkbox', {name:'方法.pdf'}).check();
  await expect(page.getByRole('button', {name:'阅读并生成战法草稿'})).toBeEnabled();
  await page.getByRole('button', {name:'阅读并生成战法草稿'}).click();
  await expect(page.getByText('开始学习', {exact:true})).toBeVisible();
  expect(removedPolls).toBe(1);
});

test('text and HTML source previews display Chinese anchors and escape scripts without an iframe', async ({ page }) => {
  const files = [{id:'txt',filename:'中文分析.txt'}, {id:'html',filename:'分析网页.html'}];
  await page.route('**/v1/tactics/**', async route => {
    expect(route.request().headers().authorization).toBe('Bearer knowledge-token');
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/nodes')) return route.fulfill({json:{items:[]}});
    if (url.pathname.endsWith('/sources')) return route.fulfill({json:{items:files}});
    if (url.pathname.endsWith('/txt/preview')) return route.fulfill({json:{preview_kind:'extracted_text',filename:'中文分析.txt',coverage:'仅提取正文文字',segments:[{anchor:'第 1 段',text:'中文风险分析：合理商业原因需要反证。'}]}});
    if (url.pathname.endsWith('/html/preview')) return route.fulfill({json:{preview_kind:'extracted_text',filename:'分析网页.html',coverage:'网页正文，不含脚本',segments:[{anchor:'正文 1',text:'<script>window.tacticInjected=true</script><img src=x onerror="window.tacticInjected=true">'}]}});
    if (url.pathname.endsWith('/html/file')) return route.fulfill({contentType:'text/html',body:'<script>window.tacticInjected=true</script>'});
    return route.fulfill({status:404,json:{detail:'unexpected route'}});
  });
  await openSettings(page);
  await page.getByRole('button', {name:'战法生成',exact:true}).click();
  await page.getByRole('button', {name:'从文章生成'}).click();
  await expect(page.getByLabel('上传学习文章')).toHaveAttribute('accept', /\.ofd/);
  await expect(page.getByLabel('上传学习文章')).toHaveAttribute('accept', /\.eid/);
  await page.getByText('中文分析.txt', {exact:true}).locator('..').locator('..').getByRole('button', {name:'查看原文'}).click();
  await expect(page.getByText('中文风险分析：合理商业原因需要反证。', {exact:true})).toBeVisible();
  await expect(page.getByText('第 1 段', {exact:true})).toBeVisible();
  await expect(page.getByText('提取正文预览，不代表原始版式。', {exact:true})).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByText('分析网页.html', {exact:true}).locator('..').locator('..').getByRole('button', {name:'查看原文'}).click();
  await expect(page.getByText('<script>window.tacticInjected=true</script><img src=x onerror="window.tacticInjected=true">', {exact:true})).toBeVisible();
  await expect(page.locator('iframe')).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).tacticInjected)).toBeUndefined();
  const download = page.waitForEvent('download');
  await page.getByRole('button', {name:'下载来源原文'}).click();
  expect((await download).suggestedFilename()).toBe('分析网页.html');
});

test('invalid text preview responses are rejected and retry does not execute raw HTML', async ({ page }) => {
  let responsePhase = 0;
  await page.route('**/v1/tactics/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/nodes')) return route.fulfill({json:{items:[]}});
    if (path.endsWith('/sources')) return route.fulfill({json:{items:[{id:'text',filename:'说明.md'}]}});
    if (path.endsWith('/text/preview')) {
      if (responsePhase === 0) return route.fulfill({json:{preview_kind:'extracted_text',segments:[{text:{unsafe:'object'}}]}});
      if (responsePhase === 1) return route.fulfill({contentType:'text/html',body:'<script>window.tacticInjected=true</script>'});
      return route.fulfill({json:{preview_kind:'extracted_text',filename:'说明.md',coverage:'可读文字',segments:[{anchor:'第 1 行',text:'已恢复正文预览'}]}});
    }
    return route.fulfill({status:404,json:{detail:'unexpected route'}});
  });
  await openSettings(page);
  await page.getByRole('button', {name:'战法生成',exact:true}).click();
  await page.getByRole('button', {name:'从文章生成'}).click();
  await page.getByRole('button', {name:'查看原文',exact:true}).click();
  await expect(page.getByText('来源正文预览格式异常，请重试或下载原文。', {exact:true})).toBeVisible();
  responsePhase = 1;
  await page.getByRole('button', {name:'重试预览'}).click();
  await expect(page.getByText('来源预览格式不受支持，请下载原文查看。', {exact:true})).toBeVisible();
  await expect(page.locator('iframe')).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).tacticInjected)).toBeUndefined();
  responsePhase = 2;
  await page.getByRole('button', {name:'重试预览'}).click();
  await expect(page.getByText('已恢复正文预览', {exact:true})).toBeVisible();
});
