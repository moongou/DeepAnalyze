"""Keep the analysis stream responsive while a bounded tool executes."""
from queue import Queue, Empty
from threading import Thread
from time import monotonic


def run_with_progress(operation, interval=5):
    events = Queue(maxsize=1)
    def run():
        try:
            events.put(('result', operation()))
        except Exception as exc:
            events.put(('error', exc))
    Thread(target=run, daemon=True, name='analysis-tool').start()
    started = monotonic()
    while True:
        try:
            kind, value = events.get(timeout=interval)
        except Empty:
            yield ('progress', int(monotonic() - started))
            continue
        if kind == 'error':
            raise value
        yield (kind, value)
        return
