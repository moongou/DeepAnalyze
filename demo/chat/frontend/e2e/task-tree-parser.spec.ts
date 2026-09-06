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
