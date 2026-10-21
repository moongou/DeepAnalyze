import { test, expect } from '@playwright/test';
import { parseTaskTreeContent } from '../lib/task-tree';

test('accept quoted braces, fenced JSON and root arrays without losing names', () => {
  const parsed = parseTaskTreeContent('说明```json\n{"tasks":[{"id":"1","name":"分布","description":"包含 } 字符"}]}\n```');
  expect(parsed?.tasks[0].name).toBe('分布');
  expect(parseTaskTreeContent('[{"title":"价格分析"}]')?.tasks[0].id).toBe('task-1');
});

test('reject incomplete, empty, duplicate and malformed nested trees', () => {
  for (const text of ['{"tasks":[]}', '{"tasks":[{}]}', '{"tasks":[{"name":"a"}', '{"tasks":[{"id":"1","name":"a"},{"id":"1","name":"b"}]}', '{"tasks":[{"name":"a","children":"bad"}]}', '- 分布\n<Code>print(1)']) {
    expect(parseTaskTreeContent(text)).toBeNull();
  }
});

test('preserves validated acceptance requirements instead of silently dropping them', () => {
  const requirements = [{ id: 'declaration', description: '报关单清单', kind: 'artifact', artifact_suffix: 'declarations.csv', columns: ['报关单号'] }];
  const result = parseTaskTreeContent(JSON.stringify({ tasks: [{ id: '5.2', name: '风险清单', requirements }] }));
  expect(result?.tasks[0]).toHaveProperty('requirements', requirements);
  const review = parseTaskTreeContent('{"tasks":[{"id":"trend","name":"趋势","requirements":[{"id":"days","text":"各月份覆盖天数相等","kind":"review","review_check":"equal_period_days","column":"period_days","min_rows":2}]}]}');
  expect(review?.tasks[0]).toHaveProperty('requirements.0', { id: 'days', text: '各月份覆盖天数相等', description: '各月份覆盖天数相等', kind: 'review', review_check: 'equal_period_days', column: 'period_days', min_rows: 2 });
  expect(parseTaskTreeContent(JSON.stringify({ tasks: [{ name: 'bad', requirements: [{ id: 'a', description: 'x', kind: 'arbitrary' }] }] }))).toBeNull();
});

test('explicit empty-result acceptance remains a strict boolean and is never enabled by default', () => {
  const task = (allow: unknown) => JSON.stringify({ tasks: [{ id: 'empty', name: '核查空结果', requirements: [
    { id: 'rows', description: '输出零命中清单', kind: 'artifact', artifact_suffix: '.csv', columns: ['报关单号'], min_rows: 1,
      ...(allow === undefined ? {} : { allow_empty: allow }) },
  ] }] });
  expect(parseTaskTreeContent(task(true))?.tasks[0]).toHaveProperty('requirements.0.allow_empty', true);
  expect(parseTaskTreeContent(task(false))?.tasks[0]).toHaveProperty('requirements.0.allow_empty', false);
  expect(parseTaskTreeContent(task(undefined))?.tasks[0].requirements?.[0]).not.toHaveProperty('allow_empty', true);
  for (const invalid of ['true', 'false', 0, 1, null, {}]) expect(parseTaskTreeContent(task(invalid))).toBeNull();
});
