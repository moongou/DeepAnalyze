# Project Guidelines

## Architecture

- 面向 `https://rainforgrain.top:8420` 的真实 ECS Web 栈是 `demo/chat/backend.py` 加 `demo/chat/frontend`。`API/` 目录下的独立服务不是当前公网登录页对应的部署目标。
- ECS 部署与运维入口集中在 `scripts/`，详细流程和人工接管命令见 `docs/ECS_DEPLOYMENT_GUIDE.md`。

## Deployment

- 默认公网部署命令是 `bash scripts/deploy_ecs_with_https.sh`。只改服务不改入口时才单独运行 `bash scripts/deploy_ecs.sh`。
- 对 ECS 做多次 SSH 操作时，优先复用控制连接，避免 banner exchange 间歇超时：`ssh -fN -o ControlMaster=yes -o ControlPersist=600 -o ControlPath=/tmp/da-ssh-%C aliyun`。
- Detached release 的状态和日志分别在 `/opt/deepanalyze/run/release-<id>.status` 与 `/opt/deepanalyze/logs/release-<id>.log`。

## Verification

- 只有在这些检查都通过后，才能判定 ECS 部署成功：远端 release 状态为 `success`、ECS 本机 `http://127.0.0.1:<api-port>/health` 返回正常、ECS 本机 `http://127.0.0.1:<frontend-port>/` 返回 `200`、公网 `https://rainforgrain.top:8420/` 返回前端 HTML、公网 `https://rainforgrain.top:8420/health` 返回健康 JSON。
- 如果 `https://rainforgrain.top:8420/health` 正常，但根路径 `/` 仍返回 JSON `404`，不要改应用代码，先执行 `bash scripts/ecs_enable_https_8420.sh`，再检查 live nginx 8420 站点块是否把 `location /` 代理到前端端口。

## Known Pitfalls

- 8420 历史上可能被 `frps` 占用；处理 HTTPS 入口前先确认它未占用该端口。
- Detached release 长时间显示 `pending` 不等于失败；如果远端 `npm install` 或 `npm ci` 仍在运行且 `demo/chat/frontend/node_modules` 持续增长，先继续等待。
- `deepanalyze-web` 如果在 systemd 下以 `status=127` 失败，优先检查是否仍通过相对 PATH 启动 Next.js；已验证可用的方式是绝对 `node` 加绝对 `next` 路径。

## Local HaiSee Handoff

- HaiSee 一次性交接使用本机 `http://127.0.0.1:8200/api/integrations/haisee/handoffs`；前端通过 `/v1/integrations/haisee/handoffs` 同源代理读取并消费令牌。
- 带 `haisee_handoff` 查询参数启动时，先以本机内建 `rfg` 空密码自动登录并验证成功，之后才清空旧会话、填入提示词和消费令牌；后续分析必须由用户手动发送。
