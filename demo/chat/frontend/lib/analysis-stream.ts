/** Only the request's own cancellation is a normal stop; other failures stay visible. */
export function isAnalysisCancelled(signal: AbortSignal): boolean {
  return signal.aborted;
}
