export const AUTH_TOKEN_STORAGE_KEY = "deepanalyze.authToken";

export function getStoredAuthToken(): string {
  if (typeof window === "undefined") {
    return "";
  }
  return String(localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) || "").trim();
}