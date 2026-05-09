# v1.1.22 Features

## 1. 三种启动硬件模式

本版本本地启动支持三种模式：

1. `Apple Silicon / MLX`
2. `GPU / CUDA/OpenCL`
3. `ONLY CPU / Remote API`

其中 `ONLY CPU` 适合这些场景：

- 本机不希望拉起本地模型
- 你已经有远程 OpenAI 兼容接口
- 你只想把本机当作前端和分析工作台

## 2. CPU Only 的系统行为

当服务以 `ONLY CPU` 启动时：

- 本地模型自启动关闭
- 系统设置不再显示本地模型预设
- 如果当前模型配置仍指向本地地址，发送分析任务会被拦截
- 必须先配置远程 API 模型，才能开始工作

## 3. 登录界面保持不变

登录界面的结构和交互保持原样。

本次只调整数据来源策略：

- 仍然显示历史用户
- 只显示最近 5 个

## 4. 本地运行方式

推荐命令：

```bash
bash start.sh
```

本地关键地址：

- 前端：`http://localhost:4000`
- API：`http://localhost:8200`
- 文件服务：`http://localhost:8100`

## 5. ECS 一键部署与恢复

发布到 ECS：

```bash
bash scripts/deploy_ecs.sh
```

后续服务管理清单：

```bash
bash scripts/ecs_service.sh status
bash scripts/ecs_service.sh start
bash scripts/ecs_service.sh restart
bash scripts/ecs_service.sh stop
bash scripts/ecs_service.sh logs
bash scripts/ecs_service.sh health
```

这些命令都在本地终端执行，脚本会自动 SSH 到 ECS。

## 6. 建议使用方式

如果你在本地开发：

- 使用 `bash start.sh`
- 选择合适的硬件模式
- 用浏览器访问 `http://localhost:4000`

如果你在云上部署 API：

- 先配置 `scripts/deploy.ecs.env`
- 再执行 `bash scripts/deploy_ecs.sh`
- 用 `ecs_service.sh` 做日常启停和排障
