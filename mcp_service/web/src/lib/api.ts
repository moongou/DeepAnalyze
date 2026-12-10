/** 管理接口客户端。所有地址都相对页面所在目录解析，兼容任意端口与路径前缀。 */

const WRITE_HEADER = "x-requested-with";
const WRITE_HEADER_VALUE = "deepanalyze-mcp";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** 页面所在目录的绝对地址（以 / 结尾）。 */
export function baseUrl(): string {
  return baseUrlFrom(document.baseURI);
}

/**
 * 由页面的 baseURI 得到部署根目录。本页使用 hash 路由（#/models 等），而 baseURI 会带上这段
 * fragment；它不是路径的一部分，必须去掉，否则拼出的接口地址会整个落进 fragment 里。
 */
export function baseUrlFrom(baseURI: string): string {
  let parsed: URL;
  try {
    parsed = new URL(baseURI);
  } catch {
    return "/";
  }
  let path = parsed.pathname;
  if (/index\.html\/?$/i.test(path)) path = path.replace(/index\.html\/?$/i, "");
  else if (/\/[^/]*\.html?$/i.test(path)) path = path.replace(/[^/]*\.html?$/i, "");
  if (!path.endsWith("/")) path += "/";
  return `${parsed.origin}${path}`;
}

/** 把报告里已做百分号编码的根相对地址（如 /workspace-files/...）转成当前部署下可访问的地址。 */
export function resolvePath(urlPath: string): string {
  return `${baseUrl()}${urlPath.replace(/^\/+/, "")}`;
}

/** 工作区内文件的相对路径（未编码）转成可访问的地址；按段做百分号编码，
 *  文件名里的空格、#、? 等字符不会破坏地址。 */
export function fileUrl(relativePath: string, download = false): string {
  const encoded = relativePath.replace(/^\/+/, "").split("/").map(encodeURIComponent).join("/");
  const url = resolvePath(`/workspace-files/${encoded}`);
  return download ? `${url}?download=1` : url;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (method !== "GET") headers.set(WRITE_HEADER, WRITE_HEADER_VALUE);
  const isForm = init.body instanceof FormData;
  if (init.body !== undefined && !isForm && !headers.has("content-type")) {
    headers.set("content-type", "application/json");
  }
  const response = await fetch(`${baseUrl()}admin/api${path}`, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });
  const text = await response.text();
  let payload: unknown = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = text;
  }
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event("da-mcp:unauthorized"));
    const detail = (payload as { error?: unknown } | null)?.error;
    throw new ApiError(
      typeof detail === "string" ? detail : `请求失败（HTTP ${response.status}）`,
      response.status,
    );
  }
  return payload as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PUT", body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body === undefined ? undefined : JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: "POST", body: form }),
};

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error);
}
