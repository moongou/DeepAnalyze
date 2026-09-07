/** A stream update proves transport activity, never business-step completion. */
export interface StreamActivityObservation {
  runId: string;
  key: string;
  changedAt: number | null;
}

export function observeStreamActivity(
  previous: StreamActivityObservation | null,
  runId: string,
  key: string | undefined,
  now: number,
): StreamActivityObservation | null {
  if (!key) return null;
  if (!previous || previous.runId !== runId) return { runId, key, changedAt: null };
  return previous.key === key ? previous : { runId, key, changedAt: now };
}

export function runtimeActivityStatus(
  historyIdleMs: number,
  stream: StreamActivityObservation | null,
  now: number,
  warningMs: number,
): { idleMs: number; historyDelayed: boolean } {
  const streamIdleMs = stream?.changedAt == null ? Infinity : Math.max(0, now - stream.changedAt);
  return {
    idleMs: Math.min(historyIdleMs, streamIdleMs),
    historyDelayed: historyIdleMs >= warningMs && streamIdleMs < warningMs,
  };
}
