"""Read authoritative, account-local schemas; uploaded knowledge remains untouched."""
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from threading import Lock

from business_knowledge.schema import connect

_REBUILD_LOCKS = tuple(Lock() for _ in range(32))


def read_json(path: Path, default):
    if not path.is_file() or path.is_symlink():
        return default
    try:
        with path.open(encoding='utf-8') as stream:
            return json.load(stream)
    except json.JSONDecodeError as error:
        raise RuntimeError('本地知识配置格式损坏。') from error


def _bind_snapshot(snapshot: dict, connections: tuple):
    source_id = str(snapshot.get('source_id') or '')
    if source_id:
        matched = tuple(item for item in connections if item.get('id') == source_id)
    else:
        project = snapshot.get('project')
        endpoint = str(snapshot.get('endpoint') or '').rstrip('/')
        matched = tuple(item for item in connections if project and endpoint
                        and str(item.get('config', {}).get('database') or '') == project
                        and str(item.get('config', {}).get('endpoint') or item.get('config', {}).get('host') or '').rstrip('/') == endpoint
                        and str(item.get('config', {}).get('schema') or '') == str(snapshot.get('schema') or ''))
    if len(matched) != 1:
        return None
    selected = matched[0]
    return {**snapshot, 'source_id': selected['id'],
            'source_label': str(selected.get('label') or snapshot.get('source_label') or selected['id'])}


def _observed_snapshot(connection, saved: dict):
    source_id = str(saved.get('id') or '')
    segment = hashlib.sha256(source_id.encode()).hexdigest()[:16]
    document = connection.execute(
        "SELECT id,updated_at,revision FROM documents WHERE source_path=? AND status='ready'",
        (f'database-exploration/{segment}/current.json',),
    ).fetchone()
    if document is None:
        return None
    entries = tuple(dict(row) for row in connection.execute(
        "SELECT table_name,field_name,data_type,description FROM entries WHERE document_id=? AND confidence='database_observed' ORDER BY id",
        (document['id'],)))
    grouped = defaultdict(list)
    for entry in entries:
        grouped[entry['table_name']] = [*grouped[entry['table_name']], entry]
    tables = tuple({'name': name, 'columns': tuple(
        {'name': item['field_name'], 'type': item['data_type'],
         'comment': item['description'].split('；当前数据库类型=')[0] if '；当前数据库类型=' in item['description'] else ''}
        for item in rows if item['field_name'])} for name, rows in grouped.items())
    return {'source_id': source_id, 'source_label': saved.get('label') or source_id,
            'refreshed_at': document['updated_at'], 'tables': tables, 'authority': 'database_full_sync'}


@lru_cache(maxsize=4)
def _cached_snapshots(root: Path, stamps: tuple) -> list:
    root = Path(root)
    raw = read_json(root / 'database_connections.json', {'connections': []})
    connections = tuple(item for item in raw.get('connections', []) if isinstance(item, dict) and item.get('id'))
    saved = read_json(root / 'current_database_knowledge_sources.json', {'sources': {}})
    current = read_json(root / 'current_database_knowledge.json', {})
    candidates = (*saved.get('sources', {}).values(), current)
    bound = tuple(result for item in candidates if isinstance(item, dict) and item.get('tables')
                  if (result := _bind_snapshot(item, connections)) is not None)
    indexed = {item['source_id']: item for item in bound}
    with connect(root / 'business_knowledge') as connection:
        if connection is not None:
            for saved_source in connections:
                observed = _observed_snapshot(connection, saved_source)
                existing = indexed.get(saved_source['id'])
                if observed and (not existing or observed['refreshed_at'] > str(existing.get('refreshed_at') or '')):
                    indexed = {**indexed, saved_source['id']: observed}
    return sorted(indexed.values(), key=lambda item: item['source_label'])


def _file_stamps(root: Path) -> tuple:
    names = ('database_connections.json', 'current_database_knowledge.json',
             'current_database_knowledge_sources.json', 'business_knowledge/knowledge.sqlite3',
             'business_knowledge/knowledge.sqlite3-wal')
    def stamp(name):
        path = root / name
        try:
            result = path.stat()
            return (name, result.st_mtime_ns, result.st_ctime_ns, result.st_size)
        except FileNotFoundError:
            return (name,)
    return tuple(stamp(name) for name in names)


def available_snapshots(root: Path) -> list:
    return _cached_snapshots(Path(root), _file_stamps(Path(root)))


@lru_cache(maxsize=32)
def _signature(root: Path, stamps: tuple, source_id: str) -> str:
    selected = next((item for item in _cached_snapshots(root, stamps) if item['source_id'] == source_id), None)
    return hashlib.sha256(json.dumps((selected, offline_revision(root)), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def offline_revision(root: Path) -> tuple:
    with connect(Path(root) / 'business_knowledge') as connection:
        if connection is None:
            return ()
        return tuple(tuple(row) for row in connection.execute(
            'SELECT id,sha256,revision,status,updated_at FROM documents ORDER BY id'))


def offline_entries(root: Path) -> tuple:
    with connect(Path(root) / 'business_knowledge') as connection:
        if connection is None:
            return ()
        return tuple(dict(row) for row in connection.execute(
            "SELECT e.*,d.namespace,d.filename,d.source_path,d.updated_at,d.revision FROM entries e "
            "JOIN documents d ON d.id=e.document_id WHERE d.status='ready' "
            "AND e.confidence<>'database_observed' AND d.source_path NOT LIKE 'database-exploration/%' "
            "AND e.table_name<>'' ORDER BY e.id"))


def ensure_dictionary(root: Path, source_id: str, force: bool = False):
    from confirmed_dictionary import DictionaryStore
    snapshots = available_snapshots(root)
    selected = next((item for item in snapshots if item['source_id'] == source_id), None)
    if selected is None:
        raise LookupError('请先为此数据源刷新当前可用数据知识或完成全量结构同步。')
    store = DictionaryStore(root)
    signature = _signature(Path(root), _file_stamps(Path(root)), source_id)
    lock = _REBUILD_LOCKS[hash((str(root), source_id)) % len(_REBUILD_LOCKS)]
    with lock:
        if force or store.revision(source_id) != signature:
            store.rebuild(selected, offline_entries(root), signature)
    return store, selected
