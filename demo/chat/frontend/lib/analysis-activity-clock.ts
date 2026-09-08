/** Local monotonic observation; server wall-clock strings are display-only. */
export interface ActivityObservation { key: string; receivedAt: number }
export function observeActivity(previous: ActivityObservation | null, key: string, now: number): ActivityObservation {
  return previous?.key === key ? previous : { key, receivedAt: now };
}
export function activityIdleMs(observation: ActivityObservation | null, key: string, now: number): number {
  return observation?.key === key ? Math.max(0, now - observation.receivedAt) : 0;
}
export function isCurrentAnalysisCallback(epoch: number, currentEpoch: number, poll: number, currentPoll: number): boolean {
  return epoch === currentEpoch && poll === currentPoll;
}
