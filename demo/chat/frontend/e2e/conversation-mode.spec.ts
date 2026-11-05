import { expect, test } from '@playwright/test';
import { workspaceArtifacts } from '../lib/workspace-artifact-list';
import { buildAnalysisRetry, createAnalysisRetryContext } from '../lib/analysis-retry';
import { extractStreamingError } from '../lib/streaming-delta';

test('chat retry retains role and does not issue risk task continuation', () => {
  const retry = buildAnalysisRetry(createAnalysisRetryContext('u:s', 'interactive', [], 'chat'), 'u:s');
  expect(retry?.options.confirmedConversationMode).toBe('chat');
  expect(retry?.message).not.toContain('任务清单');
  expect(buildAnalysisRetry(createAnalysisRetryContext('u:s', 'full_agent', [], 'chat'), 'v:s')).toBeNull();
});

test('local export rejects another account or stale session tree', () => {
  const node = { path:'generated/report.pdf', is_dir:false, size:10, modified:'3', download_url:'/workspace-files/u/session_1/generated/report.pdf' };
  expect(workspaceArtifacts(node,'u','session_1')[0].modified).toBe('3');
  expect(workspaceArtifacts(node,'v','session_1')).toEqual([]);
  expect(workspaceArtifacts(node,'u','session_2')).toEqual([]);
  expect(workspaceArtifacts({...node,path:'inputs/source.csv'},'u','session_1')).toEqual([]);
});

test('structured stream failures are explicit rather than treated as success', () => {
  expect(extractStreamingError('{"error":{"message":"模型超时"}}')).toBe('模型超时');
  expect(extractStreamingError('data: {"choices":[]}')).toBeNull();
});

test('home chat role bypasses analysis workflow and fresh analysis resets default', async ({page}) => {
  let submitted: Record<string, unknown> | null = null;
  await page.route('**/v1/config/models*', route => route.fulfill({ json: {
    roles: {
      analysis: {
        providers: [{
          id: 'chat-test', providerType: 'deepseek', label: '聊天测试模型', model: 'test-model',
          baseUrl: 'https://api.deepseek.com', apiKey: 'chat-ui-test-key', enabled: true,
        }],
        selectedId: 'chat-test',
      },
    },
    server_default_provider: { base_url: 'https://api.deepseek.com', has_api_key: true },
  } }));
  await page.route('**/v1/auth/login',route=>route.fulfill({json:{username:'rfg',access_token:'chat-ui-test'}}));
  await page.route('**/v1/files/clear*',route=>route.fulfill({json:{message:'cleared mock session'}}));
  await page.route('**/v1/chat/completions',route=>{
    submitted=route.request().postDataJSON();
    return route.fulfill({contentType:'application/x-ndjson',body:JSON.stringify({choices:[{delta:{content:'普通聊天测试回复。\n<TaskTree>{"tasks":[]}</TaskTree>'}}]})+'\n'});
  });
  await page.goto('/');
  await page.getByPlaceholder('请输入用户名').fill('rfg');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'数据分析智能体'})).toBeVisible();
  await page.getByRole('button',{name:'切换聊天或分析模式'}).click();
  await page.getByRole('menuitem',{name:'只是聊天',exact:true}).click();
  await expect(page.getByTitle('切换当前启用模型', { exact: true })).toContainText('聊天测试模型');
  const previousReports=await page.evaluate(()=>localStorage.getItem('reportTypes'));
  await page.getByRole('textbox',{name:'分析指令输入框'}).fill('PDF和PPT报告有什么不同？');
  await page.getByRole('textbox',{name:'分析指令输入框'}).press('Enter');
  await expect.poll(()=>submitted?.conversation_mode).toBe('chat');
  await expect(page.getByText('普通聊天测试回复。',{exact:false})).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await page.evaluate(()=>localStorage.getItem('reportTypes'))).toBe(previousReports);
  await page.getByTitle('开启全新分析会话',{exact:true}).click();
  await page.getByRole('button',{name:'确认开启',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'数据分析智能体'})).toBeVisible();
});

test('workspace directory selection imports only checked files and exposes their session paths', async ({page},testInfo) => {
  const {mkdir,writeFile}=await import('node:fs/promises');
  const {join}=await import('node:path');
  const directory=testInfo.outputPath('用户资料');
  await mkdir(directory,{recursive:true});
  await writeFile(join(directory,'说明.txt'),'监管代码0010，核查单位与币种。');
  let imported=false;
  await page.route('**/v1/auth/login',route=>route.fulfill({json:{username:'rfg',access_token:'workspace-ui-test'}}));
  await page.route('**/v1/user-workspace/import',route=>{
    expect(route.request().postDataBuffer()?.toString()).toContain('说明.txt');
    expect(route.request().postDataBuffer()?.toString()).toContain('["说明.txt"]');
    imported=true;
    return route.fulfill({json:{files:[{name:'说明.txt',path:'inputs/user_workspace/test/说明.txt',size:40,extraction_status:'original'}],warnings:[]}});
  });
  await page.goto('/');
  await page.getByPlaceholder('请输入用户名').fill('rfg');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await page.getByRole('button',{name:'工作空间',exact:true}).click();
  await page.getByLabel('指定本机资料目录').setInputFiles(directory);
  expect(imported).toBe(false);
  await page.getByRole('dialog').getByRole('checkbox').first().check();
  await page.getByRole('button',{name:'导入所选文件到当前会话'}).click();
  await expect.poll(()=>imported).toBe(true);
  await expect(page.getByText('所选文件工作副本已导入当前会话，可以在消息中指定分析要求。')).toBeVisible();
  await page.getByRole('dialog',{name:'本机工作空间'}).getByRole('button',{name:'Close',exact:true}).click();
  await expect(page.getByRole('textbox',{name:'分析指令输入框'})).toHaveValue(/inputs\/user_workspace\/test\/说明.txt/);
});
