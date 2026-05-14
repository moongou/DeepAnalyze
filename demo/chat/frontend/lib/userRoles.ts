const SUPERUSER_ALIASES: Record<string, string> = {
  rainforgrain: "rfg",
};

export const SUPERUSER_USERNAMES = ["rfg", "yuanmugui"] as const;

export function normalizeUsername(username?: string | null): string {
  const normalized = String(username || "").trim();
  if (!normalized) {
    return "";
  }
  return SUPERUSER_ALIASES[normalized] || normalized;
}

export function isSuperUserUsername(username?: string | null): boolean {
  const normalized = normalizeUsername(username);
  return normalized.length > 0 && SUPERUSER_USERNAMES.includes(normalized as (typeof SUPERUSER_USERNAMES)[number]);
}