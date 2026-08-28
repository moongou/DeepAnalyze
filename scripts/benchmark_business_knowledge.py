"""Repeatable synthetic SQLite/FTS import scale check; no production data is read."""
import argparse
from pathlib import Path
import json
import resource
import statistics
import sys
import tempfile
import time


def fixtures(root, count, fields):
    root.mkdir()
    for number in range(count):
        path = root / f'table_{number:05}.csv'
        rows = tuple(f'BUSINESS_TABLE_{number:05},FIELD_{number}_{field},报关单字段{field},VARCHAR(20),001=一般贸易\n' for field in range(fields))
        path.write_text('表名,字段名,字段含义,数据类型,代码含义\n' + ''.join(rows), encoding='utf-8')


def import_all(store, source):
    counts = {}
    started = time.perf_counter()
    for path in sorted(source.iterdir()):
        result = store.ingest_file(path, namespace='synthetic')
        status = result['status']
        counts = {**counts, status: counts.get(status, 0) + 1}
        if status not in ('imported', 'unchanged'):
            raise RuntimeError(result)
    return {'seconds': round(time.perf_counter() - started, 3), 'statuses': counts}


def queries(store, count, fields):
    elapsed = ()
    for number in tuple(round(i * (count - 1) / 49) for i in range(50)):
        query = f'FIELD_{number}_{fields - 1}'
        started = time.perf_counter()
        hits = store.search(query, limit=10, namespace='synthetic')
        elapsed = (*elapsed, (time.perf_counter() - started) * 1000)
        assert hits[0]['field_name'] == query, (query, hits[:1])
    return {'p50_ms': round(statistics.median(elapsed), 3), 'p95_ms': round(sorted(elapsed)[47], 3)}


def benchmark(args, store_type):
    with tempfile.TemporaryDirectory(prefix='deepanalyze-knowledge-scale-') as directory:
        root = Path(directory)
        fixtures(root / 'source', args.documents, args.fields)
        store = store_type(root / 'knowledge')
        imported = import_all(store, root / 'source')
        skipped = import_all(store, root / 'source')
        measured = queries(store, args.documents, args.fields)
        backup = store.backup(root / 'portable.sqlite3')
        restored = store_type(root / 'restored')
        restored.restore(backup)
        assert restored.stats() == store.stats()
        assert restored.search(f'FIELD_{args.documents - 1}_{args.fields - 1}')
        size = backup.stat().st_size
        stats = store.stats()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        'synthetic': True, 'files': args.documents, 'fields_per_file': args.fields,
        'first_import': imported, 'unchanged_import': skipped, 'search': measured,
        'backup_bytes': size, 'max_rss_mib': round(rss / (1024**2 if sys.platform == 'darwin' else 1024), 2),
        'restored_and_verified': True, 'stats': stats,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--documents', type=int, default=1000)
    parser.add_argument('--fields', type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.documents <= 20000 or not 1 <= args.fields <= 100:
        parser.error('documents: 1..20000; fields: 1..100')
    sys.path.insert(0, str(args.project / 'demo' / 'chat'))
    from business_knowledge.store import KnowledgeStore
    print(json.dumps(benchmark(args, KnowledgeStore), ensure_ascii=False))


if __name__ == '__main__':
    main()
