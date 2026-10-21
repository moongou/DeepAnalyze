import { readFileSync } from "node:fs"

const appVersion = readFileSync(new URL("../../../VERSION", import.meta.url), "utf8").trim()
const releaseInfo = JSON.parse(readFileSync(new URL("./lib/release-info.json", import.meta.url), "utf8"))

const stripTrailingSlash = (value) => value.replace(/\/+$/, "")

// Browser-relative bases are not upstreams: rewriting to the same route loops.
const absoluteHttpBase = (value) => {
  if (!value || !/^https?:\/\//i.test(value)) return undefined
  return stripTrailingSlash(value)
}

const backendTarget = stripTrailingSlash(
  absoluteHttpBase(process.env.DEEPANALYZE_INTERNAL_BACKEND_URL)
    || absoluteHttpBase(process.env.NEXT_PUBLIC_BACKEND_URL)
    || "http://127.0.0.1:8200"
)

const fileServerTarget = stripTrailingSlash(
  absoluteHttpBase(process.env.DEEPANALYZE_INTERNAL_FILE_SERVER_BASE)
    || absoluteHttpBase(process.env.NEXT_PUBLIC_FILE_SERVER_BASE)
    || `${backendTarget}/workspace-files`
)

/** @type {import('next').NextConfig} */
const nextConfig = {
  ...(process.env.DEEPANALYZE_NEXT_DIST_DIR ? { distDir: process.env.DEEPANALYZE_NEXT_DIST_DIR } : {}),
  env: {
    NEXT_PUBLIC_APP_VERSION: appVersion,
    NEXT_PUBLIC_APP_UPDATED_AT: releaseInfo.updatedAt,
  },
  eslint: {
    ignoreDuringBuilds: true,
  },
  typescript: {
    ignoreBuildErrors: true,
  },
  images: {
    unoptimized: true,
  },
  async rewrites() {
    return [
      {
        source: "/v1/:path*",
        destination: `${backendTarget}/v1/:path*`,
      },
      {
        source: "/workspace/:path*",
        destination: `${backendTarget}/workspace/:path*`,
      },
      {
        source: "/proxy",
        destination: `${backendTarget}/proxy`,
      },
      {
        source: "/health",
        destination: `${backendTarget}/health`,
      },
      {
        source: "/workspace-files/:path*",
        destination: `${fileServerTarget}/:path*`,
      },
    ]
  },
  webpack: (config, { isServer }) => {
    // 配置 Monaco Editor 使用本地资源
    if (!isServer) {
      config.resolve.fallback = {
        ...config.resolve.fallback,
        fs: false,
        net: false,
        tls: false,
      };
    }
    return config;
  },
}

export default nextConfig
