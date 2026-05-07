# ECS Deployment Guide

本指南对应当前仓库中的实际一键部署方式。

当前现状：

- 一键脚本部署的是 API 服务，使用 SSH 同步代码到 ECS，再由 systemd 托管。
- 本地开发前端仍由 `demo/chat/start.sh` 或根目录 `start.sh` 启动，默认端口是 `4000`。
- ECS 管理命令都在本地终端执行，脚本会自动通过 SSH 到远程机器执行 systemd 命令。

## 1. 准备条件

本地需要：

- `git`
- `ssh`
- `rsync`
- `python3`

远程 ECS 需要：

- Linux
- `systemd`
- `curl`
- 可用的 SSH 登录账号

## 2. 配置部署环境

先复制模板：

```bash
cp scripts/deploy.ecs.env.example scripts/deploy.ecs.env
```

然后重点检查这些变量：

- `ECS_HOST`：ECS 公网 IP 或可达主机名
- `ECS_USER`：远程登录用户
- `ECS_SSH_PORT`：SSH 端口
- `REMOTE_BASE_DIR`：远程部署目录，默认是 `/opt/deepanalyze`
- `REMOTE_SERVICE_NAME`：systemd 服务名，默认是 `deepanalyze-api`
- `REMOTE_API_PORT`：远程 API 端口，默认是 `8420`
- `REMOTE_FILE_PORT`：远程文件服务端口，默认是 `8421`
- `REMOTE_MODEL_API_BASE`：API 后端实际要调用的模型网关地址
- `REMOTE_CORS_ALLOW_ORIGINS`：浏览器访问 API 时允许的来源

如果你的云上不跑本地 vLLM，而是纯远程模型网关，请把 `REMOTE_MODEL_API_BASE` 改成真实远程模型地址。

## 3. 一键部署

在仓库根目录本地执行：

```bash
bash scripts/deploy_ecs.sh
```

脚本会执行这些动作：

1. 读取 `scripts/deploy.ecs.env`
2. 通过 SSH 在 ECS 上创建 release 目录
3. 用 rsync 同步仓库文件
4. 在远程共享目录创建或复用 Python 虚拟环境
5. 安装依赖
6. 写入 systemd 服务文件
7. 启动或重启 `deepanalyze-api`
8. 做远程健康检查

## 4. 服务管理清单

以下命令全部在本地终端执行：

```bash
bash scripts/ecs_service.sh status
bash scripts/ecs_service.sh start
bash scripts/ecs_service.sh restart
bash scripts/ecs_service.sh stop
bash scripts/ecs_service.sh logs
bash scripts/ecs_service.sh health
```

用途说明：

- `status`：看 systemd 当前状态
- `start`：服务挂掉后重新拉起
- `restart`：代码已更新或配置变更后重启
- `stop`：主动停止服务
- `logs`：查看最近 120 行日志
- `health`：访问远程实际生效端口的 `/health`

## 5. 故障恢复流程

当服务挂掉或意外中止时，按下面顺序排查：

1. 执行 `bash scripts/ecs_service.sh status`
2. 执行 `bash scripts/ecs_service.sh logs`
3. 如果只是进程退出，执行 `bash scripts/ecs_service.sh start`
4. 如果刚改过配置或代码，执行 `bash scripts/ecs_service.sh restart`
5. 执行 `bash scripts/ecs_service.sh health`

如果健康检查失败，重点检查：

- 远程依赖是否安装成功
- `REMOTE_MODEL_API_BASE` 是否能从 ECS 机器访问
- `REMOTE_CORS_ALLOW_ORIGINS` 是否和实际前端来源一致
- 目标端口是否已被别的服务占用

## 6. 常见命令清单

首次部署：

```bash
bash scripts/deploy_ecs.sh
```

查看状态：

```bash
bash scripts/ecs_service.sh status
```

查看日志：

```bash
bash scripts/ecs_service.sh logs
```

服务异常后重新拉起：

```bash
bash scripts/ecs_service.sh start
```

重新发布后重启：

```bash
bash scripts/ecs_service.sh restart
```

停止服务：

```bash
bash scripts/ecs_service.sh stop
```

健康检查：

```bash
bash scripts/ecs_service.sh health
```

## 7. 与当前仓库保持一致的说明

- 本地前端开发入口是 `http://localhost:4000`
- 本地 API 默认端口是 `8200`
- 本地文件服务默认端口是 `8100`
- 根目录 `start.sh` 现在支持三种启动硬件模式：MLX、GPU、ONLY CPU
- ONLY CPU 模式不会启动本地模型进程，前端必须改用远程 API 模型配置
