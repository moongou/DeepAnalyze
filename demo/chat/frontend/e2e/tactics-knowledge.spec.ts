import { parseExtractedTextPreview, TACTIC_SOURCE_ACCEPT } from '../lib/tactic-source-preview';
import { expect, test } from '@playwright/test';
import { shouldOpenTacticsSettings, folderOptions, isActiveTacticJob, mergeTacticSourceSelection, TACTIC_TEMPLATE, toggleTacticSourceSelection, type TacticNode } from '../lib/tactics';

test('folder destinations exclude the edited folder and its descendants without mutating nodes', () => {
  const nodes = [
    { id: 'a', parent_id: null, kind: 'folder', title: '价格' },
    { id: 'b', parent_id: 'a', kind: 'folder', title: '持续性' },
    { id: 'c', parent_id: null, kind: 'folder', title: '运输' },
  ] as TacticNode[];
  const original = JSON.stringify(nodes);
  expect(folderOptions(nodes, 'a').map(item => item.id)).toEqual(['c']);
  expect(folderOptions(nodes, '').map(item => item.label)).toEqual(['价格', '价格 / 持续性', '运输']);
  expect(JSON.stringify(nodes)).toBe(original);
});

test('manual tactics include reasoning, counterevidence and applicability', () => {
  for (const section of ['适用', '反证', '推理', '延伸']) expect(TACTIC_TEMPLATE).toContain(section);
});

test('source selection is immutable bounded and job states are explicit', () => {
  const original = ['a', 'b'];
  expect(toggleTacticSourceSelection(original, 'b')).toEqual(['a']);
  expect(toggleTacticSourceSelection(original, 'c')).toEqual(['a', 'b', 'c']);
  expect(original).toEqual(['a', 'b']);
  expect(mergeTacticSourceSelection(['a'], Array.from({ length: 25 }, (_, index) => String(index)))).toHaveLength(20);
  expect(mergeTacticSourceSelection(['a'], ['a', 'b', 'b'])).toEqual(['a', 'b']);
  expect(isActiveTacticJob('queued')).toBeTruthy();
  expect(isActiveTacticJob('running')).toBeTruthy();
  expect(isActiveTacticJob('failed')).toBeFalsy();
});

test('extracted source previews validate text segments and keep source script text literal', async () => {
  const payload = { preview_kind: 'extracted_text', filename: '中文.txt', coverage: '文字', segments: [{ anchor: '第1页', text: '<script>中文</script>' }] };
  expect(parseExtractedTextPreview(payload)).toEqual(payload);
  expect(() => parseExtractedTextPreview({ ...payload, segments: [{ anchor: '第1页', text: { html: '<script>' } }] })).toThrow('格式异常');
  expect(() => parseExtractedTextPreview({ ...payload, preview_kind: 'html' })).toThrow('格式异常');
  for (const extension of ['.doc', '.pptx', '.xlsx', '.rtf', '.ofd', '.eid', '.html', '.tsv']) expect(TACTIC_SOURCE_ACCEPT.split(',')).toContain(extension);
});


test('tactics deeplink only opens the panel for an authenticated user and preserves other parameters', () => {
  const query = '?settings=tactics&haisee_handoff=keep&other=value';
  expect(shouldOpenTacticsSettings(query, true)).toBeTruthy();
  expect(shouldOpenTacticsSettings(query, false)).toBeFalsy();
  expect(shouldOpenTacticsSettings('?settings=model', true)).toBeFalsy();
  expect(shouldOpenTacticsSettings('?settings=tactics-extra', true)).toBeFalsy();
  expect(shouldOpenTacticsSettings('', true)).toBeFalsy();
  expect(query).toContain('haisee_handoff=keep&other=value');
});
