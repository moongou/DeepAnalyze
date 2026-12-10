/** 使用官方 MCP TypeScript SDK 连接当前服务的 /mcp 端点。 */
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { baseUrl } from "./api";
import type { McpToolInfo } from "./types";

const SESSION_TOKEN_KEY = "da-mcp-console-token";

export function loadSavedConsoleToken(): string {
  try {
    return sessionStorage.getItem(SESSION_TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveConsoleToken(token: string): void {
  try {
    if (token) sessionStorage.setItem(SESSION_TOKEN_KEY, token);
    else sessionStorage.removeItem(SESSION_TOKEN_KEY);
  } catch {
    /* 浏览器禁用 sessionStorage 时忽略 */
  }
}

export function defaultMcpUrl(): string {
  return `${baseUrl()}mcp`;
}

export interface McpCallOutcome {
  isError: boolean;
  text: string;
  json: unknown;
  raw: unknown;
  elapsedMs: number;
}

export class McpSession {
  private client: Client;
  private transport: StreamableHTTPClientTransport;
  readonly endpoint: string;
  serverInfo: { name: string; version: string } | null = null;

  private constructor(
    endpoint: string,
    client: Client,
    transport: StreamableHTTPClientTransport,
  ) {
    this.endpoint = endpoint;
    this.client = client;
    this.transport = transport;
  }

  static async connect(endpoint: string, token: string): Promise<McpSession> {
    const cleanToken = token.trim();
    if (!cleanToken) throw new Error("请先填入访问令牌");
    let url: URL;
    try {
      url = new URL(endpoint.trim());
    } catch {
      throw new Error("MCP 地址格式无效");
    }
    const client = new Client({ name: "deepanalyze-mcp-console", version: "1.0.0" });
    const transport = new StreamableHTTPClientTransport(url, {
      authProvider: {
        token: async () => cleanToken,
      },
    });
    await client.connect(transport);
    const session = new McpSession(url.toString(), client, transport);
    const version = client.getServerVersion();
    if (version) {
      session.serverInfo = { name: version.name, version: version.version };
    }
    return session;
  }

  async listTools(): Promise<McpToolInfo[]> {
    const result = await this.client.listTools();
    return result.tools.map((tool) => ({
      name: tool.name,
      title: tool.title,
      description: tool.description,
      inputSchema: (tool.inputSchema ?? {}) as Record<string, unknown>,
      annotations: tool.annotations as Record<string, unknown> | undefined,
    }));
  }

  async callTool(name: string, args: Record<string, unknown>): Promise<McpCallOutcome> {
    const started = performance.now();
    const raw = await this.client.callTool({ name, arguments: args });
    const elapsedMs = Math.round(performance.now() - started);
    const content = Array.isArray(raw.content) ? raw.content : [];
    const texts: string[] = [];
    for (const block of content) {
      if (block && typeof block === "object" && "type" in block && block.type === "text" && "text" in block) {
        texts.push(String(block.text));
      }
    }
    const text = texts.join("\n");
    let json: unknown = null;
    if ("structuredContent" in raw && raw.structuredContent !== undefined) {
      json = raw.structuredContent;
    } else if (text.trim().startsWith("{") || text.trim().startsWith("[")) {
      try {
        json = JSON.parse(text);
      } catch {
        json = null;
      }
    }
    return {
      isError: Boolean(raw.isError),
      text,
      json,
      raw,
      elapsedMs,
    };
  }

  async close(): Promise<void> {
    try {
      await this.client.close();
    } catch {
      /* 关闭阶段忽略传输错误 */
    }
    try {
      await this.transport.close();
    } catch {
      /* 忽略 */
    }
  }
}
