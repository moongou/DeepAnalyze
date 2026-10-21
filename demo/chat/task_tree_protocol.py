"""Validate model task plans before exposing them as interactive control data."""
import json
import re


def _requirements(value):
    if not isinstance(value, list) or not value or len(value) > 30:
        raise ValueError('invalid acceptance requirements')
    result = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError('invalid requirement')
        identifier, text = item.get('id'), item.get('text', item.get('description'))
        kind = item.get('kind', 'execution')
        if (not isinstance(identifier, str) or not 0 < len(identifier) <= 128
                or not isinstance(text, str) or not 0 < len(text.strip()) <= 4000
                or kind not in ('execution', 'artifact', 'review')):
            raise ValueError('invalid requirement fields')
        if identifier in {requirement['id'] for requirement in result}:
            raise ValueError('duplicate requirement')
        columns = item.get('columns', [])
        suffix = item.get('artifact_suffix', '')
        minimum = item.get('min_rows', 0)
        if (not isinstance(columns, list) or len(columns) > 256
                or any(not isinstance(column, str) or not column or len(column) > 256 for column in columns)
                or not isinstance(suffix, str) or len(suffix) > 16
                or not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 0
                or not isinstance(item.get('allow_empty', False), bool)):
            raise ValueError('invalid artifact requirements')
        result = [*result, {**item, 'id': identifier, 'text': text, 'kind': kind}]
    return result


def _nodes(items, seen, depth=0):
    if not isinstance(items, list) or depth > 12:
        raise ValueError('invalid children')
    result = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or len(seen) >= 200:
            raise ValueError('invalid node')
        name = item.get('name', item.get('title'))
        if not isinstance(name, str) or not name.strip():
            raise ValueError('missing name')
        node_id = str(item.get('id', f'task-{len(seen) + 1}'))
        if not node_id or node_id in seen:
            raise ValueError('duplicate id')
        seen.add(node_id)
        description = item.get('description', '')
        if not isinstance(description, str):
            raise ValueError('invalid description')
        children = _nodes(item.get('children', []), seen, depth + 1)
        node = dict(id=node_id, name=name, description=description, children=children)
        if 'requirements' in item:
            node = {**node, 'requirements': _requirements(item['requirements'])}
        result.append(node)
    return result


def parse_task_tree(raw):
    if not isinstance(raw, str) or len(raw) > 100_000:
        return None
    text = raw.strip()
    # JSONDecoder handles braces inside quoted strings; do not guess truncated JSON.
    start = next((i for i, char in enumerate(text) if char in '{['), None)
    if start is None:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
        items = value.get('tasks') if isinstance(value, dict) else value
        if not isinstance(items, list) or not items:
            return None
        return {'tasks': _nodes(items, set())}
    except (ValueError, TypeError, RecursionError):
        return None


def task_tree_action(mode, selected, valid):
    if str(mode).lower() != 'interactive' or selected:
        return 'continue'
    return 'wait' if valid else 'repair'


class TaskTreeStream:
    """Hold partial opening tags and suppress unvalidated model control payloads."""
    def __init__(self):
        self.pending = ''
        self.blocked = False

    def feed(self, delta):
        if self.blocked:
            return ''
        self.pending += delta
        match = re.search(r'<tasktree>', self.pending, re.I)
        if match:
            output = self.pending[:match.start()]
            self.pending = ''
            self.blocked = True
            return output
        # Keep only suffix that could be a split opening tag.
        keep = next((n for n in range(min(9, len(self.pending)), 0, -1)
                     if '<tasktree>'.startswith(self.pending[-n:].lower())), 0)
        output = self.pending[:-keep] if keep else self.pending
        self.pending = self.pending[-keep:] if keep else ''
        return output

    def finish(self):
        output = self.pending
        self.pending = ''
        return output
