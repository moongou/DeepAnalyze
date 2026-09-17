export function extractStreamingDelta(line: string): string | null {
  let payload = String(line || "").trim();
  if (!payload) return null;
  if (/^(?:event|id|retry):/.test(payload) || payload.startsWith(":")) return null;
  if (payload.startsWith("data:")) {
    payload = payload.replace(/^data:\s*/i, "").trim();
  }
  if (!payload || payload === "[DONE]") return null;

  try {
    const json = JSON.parse(payload);
    const choice = Array.isArray(json?.choices) ? json.choices[0] : undefined;
    const deltaContent = choice?.delta?.content;
    if (typeof deltaContent === "string") return deltaContent;
    const messageContent = choice?.message?.content;
    if (typeof messageContent === "string") return messageContent;
    if (typeof json?.delta === "string") return json.delta;
    if (typeof json?.content === "string") return json.content;
    if (typeof json?.text === "string") return json.text;
    if (typeof json?.token === "string") return json.token;
    return null;
  } catch {
    return payload;
  }
}

export function extractStreamingError(line: string): string | null {
  try {
    const value = JSON.parse(line.trim().replace(/^data:\s*/i, ""));
    return typeof value?.error?.message === "string" ? value.error.message : null;
  } catch {
    return null;
  }
}
