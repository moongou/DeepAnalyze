# Local Service Management

本文件描述当前仓库在本地的真实启动和维护方式。

## 1. 本地启动入口

推荐使用仓库根目录脚本：

```bash
bash start.sh
```

当前启动时会出现三种硬件选项：

1. `Apple Silicon / MLX`
2. `GPU / CUDA/OpenCL`
3. `ONLY CPU / Remote API`

也可以直接指定：

```bash
bash start.sh --backend mlx
bash start.sh --backend gpu
bash start.sh --backend cpu
```

## 2. 端口清单

本地实际端口如下：

- 前端：`http://localhost:4000`
- API：`http://localhost:8200`
- 文件服务：`http://localhost:8100`
- 本地模型服务：`http://localhost:8000/v1`，仅在 MLX 或 GPU 模式下会尝试启动

## 3. ONLY CPU 模式说明

选择 `ONLY CPU / Remote API` 后：

- 本地 MLX / vLLM 不会自动启动
- 系统设置里的本地模型预设会被隐藏
- 如果当前还是本地模型地址，分析任务无法开始
- 用户必须先在系统设置里改成远程 API 模型，并补全模型名和需要的 API Key

这正是当前仓库里的实际行为。

## 4. 启动后检查项

启动成功后你应该看到：

- 前端地址输出为 `http://localhost:4000`
- API 地址输出为 `http://localhost:8200`
- 文件服务地址输出为 `http://localhost:8100`

如果选择的是 MLX 或 GPU 模式，还会看到模型服务相关日志。

## 5. 停止服务

在仓库根目录执行：

```bash
bash stop.sh
```

## 6. 常用本地运维清单

启动服务：

```bash
bash start.sh
```

停止服务：

```bash
bash stop.sh
```

查看前端日志：

```bash
tail -n 120 demo/chat/logs/frontend.log
```

查看后端日志：

```bash
tail -n 120 demo/chat/logs/backend.log
```

查看模型日志：

```bash
tail -n 120 demo/chat/logs/model.log
```

## 7. 登录界面说明

登录界面保持原有样式不变。

当前行为是：

- 仍然会列出历史用户
- 只显示最近的 5 个用户

## 8. 故障排查

如果前端打不开：

- 先确认 `demo/chat/logs/frontend.log` 是否有报错
- 确认端口 `4000` 没有被其他进程占用

如果 API 不可用：

- 查看 `demo/chat/logs/backend.log`
- 访问 `http://localhost:8200/health`

如果是 ONLY CPU 模式却无法开始分析：

- 这是预期行为，说明还没有配置远程模型
- 进入系统设置，选择远程模型预设
- 填写模型地址、模型名和 API Key

## 9. 真实启动关系

根目录 `start.sh` 负责：

- 选择硬件模式
- 注入前端运行时环境变量
- 跳转执行 `demo/chat/start.sh`

`demo/chat/start.sh` 负责：

- 清理旧进程
- 启动后端
- 启动前端
- 在非 CPU 模式下按需拉起本地模型服务
