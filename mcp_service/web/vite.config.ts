import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// 资源引用一律用相对路径：页面可以挂在任意端口或路径前缀下，不需要重新构建。
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  server: {
    // 本地开发时把接口与 MCP 端点转发到正在运行的服务。
    port: 5173,
    proxy: {
      "/admin": "http://127.0.0.1:8300",
      "/mcp": "http://127.0.0.1:8300",
      "/workspace-files": "http://127.0.0.1:8300",
      "/healthz": "http://127.0.0.1:8300",
    },
  },
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false },
});
