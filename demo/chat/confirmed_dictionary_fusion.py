"""Deterministic fusion: physical identity wins; competing semantics stay visible."""
from collections import Counter, defaultdict
import re


def _name(value) -> str:
    return str(value or '').strip()


def _business_name(entry: dict, field: bool) -> str:
    label = r'(?:字段中文名|中文字段名|字段中文名称|列中文名|中文列名|中文名|中文名称|字段含义)' if field else r'(?:表中文名|中文表名|表中文名称)'
    match = re.search(r'(?:^|[；\n])\s*' + label + r'\s*[:：]\s*([^；\n]+)', str(entry.get('text') or ''))
    return match.group(1).strip() if match else ''


def _length(column: dict) -> str:
    explicit = column.get('length', column.get('data_length'))
    if explicit is not None:
        return str(explicit)
    match = re.search(r'\b(?:var)?(?:n?char|binary)\s*\(\s*(\d+)\s*\)', str(column.get('type') or ''), re.I)
    return match.group(1) if match else ''


def _matching_entries(names: tuple, entries) -> dict:
    physical = {name: name for name in names}
    suffixes = Counter(name.rsplit('.', 1)[-1] for name in names)
    by_suffix = {name.rsplit('.', 1)[-1]: name for name in names}
    grouped = defaultdict(list)
    for entry in entries:
        candidate = _name(entry.get('table_name'))
        target = physical.get(candidate)
        match = 'exact'
        if target is None and '.' not in candidate and suffixes[candidate] == 1:
            target, match = by_suffix[candidate], 'omitted_qualifier'
        if target is not None:
            key = (target, _name(entry.get('field_name')))
            grouped[key] = [*grouped[key], {**entry, 'match': match}]
    return grouped


def _semantics(entries: tuple, field: bool) -> dict:
    fields = ('description', 'code_values', 'chinese_name')
    augmented = tuple({**item, 'chinese_name': _business_name(item, field)} for item in entries)
    values = {key: tuple(dict.fromkeys(_name(item.get(key)) for item in augmented if _name(item.get(key)))) for key in fields}
    conflicts = tuple({'field': key, 'values': values[key]} for key in fields if len(values[key]) > 1)
    provenance_keys = ('filename', 'sheet_name', 'row_number', 'namespace', 'source_path', 'confidence', 'match', 'revision', 'updated_at')
    return {**{key: '；'.join(values[key]) for key in fields}, 'conflicts': conflicts,
            'provenance': tuple({**{key: item.get(key, '') for key in provenance_keys},
                                 'table_name': item.get('table_name', ''),
                                 'description': item.get('description', ''), 'code_values': item.get('code_values', '')}
                                for item in augmented),
            'source_text': '\n'.join(str(item.get('text') or '') for item in augmented)}


def fuse_tables(snapshot: dict, offline) -> tuple:
    tables = tuple(item for item in snapshot.get('tables', ()) if item.get('name') and not item.get('error'))
    matched = _matching_entries(tuple(item['name'] for item in tables), offline)
    supplements = defaultdict(list)
    for (table_name, field_name), entries in matched.items():
        if field_name:
            additions = tuple({**item, 'description': label, 'code_values': ''}
                              for item in entries if (label := _business_name(item, False)))
            supplements[table_name] = [*supplements[table_name], *additions]
    def table_rows(table):
        name = table['name']
        common = {'table_name': name, 'source_id': snapshot['source_id'], 'source_label': snapshot.get('source_label', '')}
        explicit = tuple(matched.get((name, ''), ()))
        from_fields = tuple(supplements.get(name, ()))
        table_semantics = _semantics((*explicit, *from_fields), False)
        table_row = {**common, **table_semantics, 'field_name': '', 'data_type': '', 'data_length': '',
                     'db_comment': str(table.get('comment') or ''), 'is_partition': False}
        columns = tuple({**common, **_semantics(tuple(matched.get((name, column['name']), ())), True),
                         'field_name': column['name'], 'data_type': str(column.get('type') or ''),
                         'data_length': _length(column), 'db_comment': str(column.get('comment') or ''),
                         'is_partition': bool(column.get('is_partition')), 'nullable': column.get('nullable'),
                         'table_chinese_name': table_semantics['chinese_name'],
                         'table_description': table_semantics['description']}
                        for column in table.get('columns', ()) if column.get('name'))
        header = {**table_row, 'column_count': len(columns),
                  'conflict_count': sum(bool(item['conflicts']) for item in (table_row, *columns))}
        return (header, *columns)
    return tuple(row for table in tables for row in table_rows(table))
