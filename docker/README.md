# DeepAnalyze Docker 环境

本目录提供 DeepAnalyze 的 Docker 镜像打包、部署、管理全套脚本与文档。

## 文件

| 文件 | 作用 |
| ---- | ---- |
| `Dockerfile.local` | **CPU 全栈镜像**（推荐，python:3.11 基础，约 3–4GB） |
| `Dockerfile` | GPU 镜像（nvidia/cuda + vLLM，约 17GB，需 NVIDIA Container Toolkit） |
| `build_image.sh` | **打包脚本**：构建镜像 + 自动打 tag + 可选导出离线分发包 |
| `deploy.sh` | **一键部署/管理脚本**（在目标机运行） |
| `deploy.env.example` | 部署环境变量模板（端口、镜像、模型 API、数据目录） |
| `docker-compose.yml` | 可选：GPU + MongoDB 的 compose 编排 |
| `local-entrypoint.sh` | CPU 镜像容器入口（自动起 backend + frontend） |
| `.dockerignore` | 构建时排除的文件 |
| `DEPLOYMENT_GUIDE.md` | **完整部署指南**（端口、镜像管理、排障，必读） |

## 快速开始

### 1. 打包（开发机）
```bash
bash docker/build_image.sh --export      # CPU 镜像 + 离线分发包 -> dist/
bash docker/build_image.sh --gpu --export # GPU 版
```

### 2. 部署（目标机）
把 `dist/` 整个目录拷到目标机，然后：
```bash
cp deploy.env.example deploy.env && vi deploy.env
bash deploy.sh setup          # 导入镜像 + 启动 + 健康检查
```
访问 `http://<目标机IP>:4000`。

### 3. 管理
```bash
bash deploy.sh status | logs -f | stop | start | restart | upgrade <new.tar.gz> | uninstall
```

详细说明见 [`DEPLOYMENT_GUIDE.md`](./DEPLOYMENT_GUIDE.md)。

## 镜像与端口

| 服务 | 容器端口 | 默认宿主端口 |
| ---- | -------- | ------------ |
| 前端 Web UI | 4000 | 4000 |
| 后端 API（`/health`） | 8200 | 8200 |
| 文件服务 | 8100 | 8100 |
| 本地模型 API（仅 GPU） | 8000 | 8000 |

CPU 模式下推理走远程 OpenAI 兼容 API（在 `deploy.env` 配 `MODEL_API_KEY`）。