"""Track transport activity separately from useful model output, without reasoning text."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class StreamProgress:
    last_content: float
    last_heartbeat: float
    last_activity: float | None = None
    activity: str = 'silent'
    heartbeat_seconds: float = 5
    content_timeout_seconds: float = 300

    @classmethod
    def start(cls, now: float, **limits):
        return cls(last_content=now, last_heartbeat=now, **limits)

    def observe(self, now: float, *, content=False, reasoning=False):
        return replace(
            self, last_activity=now,
            activity='content' if content else 'reasoning' if reasoning else 'metadata',
            last_content=now if content else self.last_content,
            last_heartbeat=now if content else self.last_heartbeat,
        )

    def poll(self, now: float):
        elapsed = max(0, now - self.last_content)
        expired = elapsed >= self.content_timeout_seconds
        if not expired and now - self.last_heartbeat < self.heartbeat_seconds:
            return self, None
        recent = self.last_activity is not None and now - self.last_activity <= self.heartbeat_seconds
        event = {
            'kind': 'timeout' if expired else 'heartbeat',
            'activity': self.activity if recent else 'silent',
            'seconds_without_content': int(elapsed),
        }
        return replace(self, last_heartbeat=now), event


def content_wait_timeout() -> float:
    """Bound useful-output waits independently of HTTP socket read inactivity."""
    import os
    import math
    try:
        configured = float(os.environ.get('DEEPANALYZE_LLM_CONTENT_WAIT_SECONDS', '300'))
    except ValueError:
        return 300
    return min(1800, max(30, configured)) if math.isfinite(configured) else 300
