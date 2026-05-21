const stripTrailingSlash = (value) => value.replace(/\/+$/, "")

const backendTarget = stripTrailingSlash(
  process.env.DEEPANALYZE_INTERNAL_BACKEND_URL
    || process.env.NEXT_PUBLIC_BACKEND_URL
    || "http://127.0.0.1:8200"
)

const fileServerTarget = stripTrailingSlash(
  process.env.DEEPANALYZE_INTERNAL_FILE_SERVER_BASE
    || process.env.NEXT_PUBLIC_FILE_SERVER_BASE
    || `${backendTarget}/workspace-files`
)

/** @type {import('next').NextConfig} */
const nextConfig = {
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
