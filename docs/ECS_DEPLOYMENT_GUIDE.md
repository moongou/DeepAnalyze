# ECS Deployment Guide

本指南对应当前仓库中的实际 ECS 一键部署与人工接管方式。

当前现状：

- 一键脚本部署的是 `demo/chat/backend.py` 加 `demo/chat/frontend` 这套真实用户界面栈，不是 `API/` 目录下的独立服务。
- 部署脚本使用 detached release 流程：本地通过 SSH/rsync 推送代码，远程在 release 目录内构建，再由 systemd 接管前后端。
- 本地开发前端仍由 `demo/chat/start.sh` 或根目录 `start.sh` 启动，默认端口是 `4000`。
- ECS 管理命令都在本地终端执行，脚本会自动通过 SSH 到远程机器执行 systemd 命令。
- HTTPS 8420 入口由 `scripts/ecs_enable_https_8420.sh` 负责修复和幂等维护，证书默认读取 Let's Encrypt 目录。
- 公网正确结果应当是：`https://rainforgrain.top:8420/` 返回前端登录页 HTML，`https://rainforgrain.top:8420/health` 返回后端健康检查 JSON。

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
- `REMOTE_MODEL_API_BASE`：API 后端实际要调用的云端模型网关地址，不能再写成 ECS 本机 `localhost`
- `REMOTE_MODEL_API_KEY`：可选，云端模型网关鉴权密钥
- `REMOTE_DEFAULT_PROVIDER_TYPE`：ECS 默认 provider 类型，建议与云网关协议一致，例如 `openai_compatible`
- `REMOTE_DEFAULT_PROVIDER_LABEL`：ECS 默认 provider 显示名，例如 `Ollama（云端）`
- `REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS`：是否在部署时清理 ECS 历史 release 中的本地权重目录
- `REMOTE_CORS_ALLOW_ORIGINS`：浏览器访问 API 时允许的来源
- `REMOTE_DOMAIN`：HTTPS 入口域名，默认是 `rainforgrain.top`
- `REMOTE_NGINX_SITE_FILE`：要注入 8420 TLS 站点块的 nginx 配置文件
- `REMOTE_SSL_CERT_DIR`：证书目录，默认是 `/etc/letsencrypt/live/<域名>`

当前 ECS 部署默认按“纯云模型”处理：

- 不上传 `DeepAnalyze-8B`、`DeepAnalyze-8B-MLX-*` 等本地权重目录
- 不允许把 `REMOTE_MODEL_API_BASE` 配成 `localhost` / `127.0.0.1`
- 会在远端部署时清理历史 release 里残留的本地权重目录
- 会把 ECS 的默认 provider 改成云端模型入口，避免继续指向本地 MLX / vLLM

如果你的云上不跑本地 vLLM，而是纯远程模型网关，请把 `REMOTE_MODEL_API_BASE` 改成真实远程模型地址，并按需填写 `REMOTE_MODEL_API_KEY`。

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
5. 安装 Python 与报表导出依赖
6. 为 `demo/chat/frontend` 安装或复用前端依赖并执行 `next build`
7. 写入后端和前端的 systemd 服务文件
8. 启动或重启 `deepanalyze-api` 与 `deepanalyze-web`
9. 做远程后端和前端健康检查

如果你还要同时修复 HTTPS 8420 入口，可以直接执行：

```bash
bash scripts/deploy_ecs_with_https.sh
```

这个包装脚本会先部署 API，再执行 `scripts/ecs_enable_https_8420.sh`。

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

如果 `bash scripts/deploy_ecs_with_https.sh` 长时间停在 `Remote release pending`，不要直接判定失败，先按下面顺序确认它是在正常构建还是已经卡住：

1. 可选但推荐，先建立复用 SSH 主连接，避免反复握手导致误报：

```bash
ssh -fN -o ControlMaster=yes -o ControlPersist=600 -o ControlPath=/tmp/da-ssh-%C aliyun
```

1. 查看 detached release 的状态和日志：

```bash
ssh -o ControlPath=/tmp/da-ssh-%C aliyun \
  'cat /opt/deepanalyze/run/release-<release-id>.status; echo ---; tail -n 80 /opt/deepanalyze/logs/release-<release-id>.log'
```

1. 查看远程是否仍在正常安装或构建前端：

```bash
ssh -o ControlPath=/tmp/da-ssh-%C aliyun \
  'ps -ef | egrep "ecs_remote_release|npm install|npm ci|next build|next start" | grep -v grep'

ssh -o ControlPath=/tmp/da-ssh-%C aliyun \
  'du -sh /opt/deepanalyze/releases/<release-id>/demo/chat/frontend/node_modules'
```

1. 如果状态仍是 `running`，同时 `npm install` 或 `npm ci` 还在运行，并且 `node_modules` 大小持续增长，说明 release 还在正常推进，应继续等待。

1. 最终判定不要只看日志尾部，必须同时看状态文件和本机健康检查：

```bash
ssh -o ControlPath=/tmp/da-ssh-%C aliyun 'cat /opt/deepanalyze/run/release-<release-id>.status'
ssh -o ControlPath=/tmp/da-ssh-%C aliyun 'curl -fsS http://127.0.0.1:18420/health'
ssh -o ControlPath=/tmp/da-ssh-%C aliyun 'curl -fsSI http://127.0.0.1:18400/ | sed -n "1,6p"'
```

如果公网 `https://rainforgrain.top:8420/health` 打不开，但 `bash scripts/ecs_service.sh health` 正常，按下面顺序处理：

1. 执行 `curl -vkI https://rainforgrain.top:8420/health`
2. 如果出现 TLS 握手异常或 `packet length too long`，说明 8420 当前不是有效 HTTPS
3. 执行 `bash scripts/ecs_enable_https_8420.sh`
4. 如果脚本提示 `port 8420 is still occupied by a non-nginx process`，先登录 ECS 释放该进程，再重跑脚本
5. 再执行 `curl -vkI https://rainforgrain.top:8420/health`

`scripts/ecs_enable_https_8420.sh` 当前会额外做这些保护：

- 校验证书文件是否存在
- 对 nginx 8420 站点块做幂等更新，而不是重复追加
- 明确启用 `TLSv1.2` 和 `TLSv1.3`
- 如果 `frps` 仍占用 8420，会先停止并禁用它
- 如果 8420 仍被其他非 nginx 进程占用，会直接失败并打印占用信息

如果公网 `https://rainforgrain.top:8420/health` 已经正常，但 `https://rainforgrain.top:8420/` 仍返回 JSON `404`，说明 live nginx 8420 根路径还在错误地代理到 API，而不是前端。按下面顺序处理：

1. 执行：

```bash
bash scripts/ecs_enable_https_8420.sh
```

1. 检查 live nginx 8420 配置块：

```bash
ssh aliyun 'nginx -T 2>/dev/null | sed -n "/deepanalyze-8420 begin/,/deepanalyze-8420 end/p"'
```

1. 确认 `location /` 代理到了前端端口，`/health`、`/api`、`/v1` 和 `/workspace-files` 分别代理到了正确后端。

1. 重新验证：

```bash
curl -vkI https://rainforgrain.top:8420/
curl -vk https://rainforgrain.top:8420/health
```

## 6. 常见命令清单

首次部署：

```bash
bash scripts/deploy_ecs.sh
```

首次部署并同时修复 HTTPS：

```bash
bash scripts/deploy_ecs_with_https.sh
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

公网 HTTPS 探测：

```bash
curl -vkI https://rainforgrain.top:8420/health
curl -vkI https://rainforgrain.top:8420/
```

## 8. 未来模型部署检查表

让任何后续模型或人工部署时，都先按这份最小检查表执行，不要跳步：

1. 确认目标仍然是 `demo/chat` 前后端栈，而不是 `API/` 服务。
2. 优先执行 `bash scripts/deploy_ecs_with_https.sh`，不要把 HTTPS 8420 修复遗漏到部署之后的口头步骤里。
3. 如果脚本显示 `pending`，先看 release 状态文件、release 日志、远端进程和 `node_modules` 增长，再决定是否中止。
4. 只有在远端 release 状态为 `success`、后端本机健康检查通过、前端本机 `HEAD /` 返回 `200`、公网根路径返回 HTML、公网 `/health` 返回 JSON 后，才能宣布成功。
5. 如果公网 `/health` 正常但 `/` 仍是 JSON `404`，优先处理 nginx 8420 根路径代理，不要误判成前端构建失败。

## 7. 与当前仓库保持一致的说明

- 本地前端开发入口是 `http://localhost:4000`
- 本地 API 默认端口是 `8200`
- 本地文件服务默认端口是 `8100`
- 根目录 `start.sh` 现在支持三种启动硬件模式：MLX、GPU、ONLY CPU
- ONLY CPU 模式不会启动本地模型进程，前端必须改用远程 API 模型配置
