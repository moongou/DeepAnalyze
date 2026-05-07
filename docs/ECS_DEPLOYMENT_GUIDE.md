# DeepAnalyze ECS 部署和服务管理指南

## 快速命令参考

### 1. 首次部署到 ECS

```bash
# 方式 A: 标准部署（HTTP）
bash scripts/deploy_ecs.sh

# 方式 B: 部署并启用 HTTPS 8420
bash scripts/deploy_ecs_with_https.sh
```

### 2. 服务管理

```bash
# 查看服务状态
bash scripts/ecs_service.sh status

# 重启服务
bash scripts/ecs_service.sh restart

# 停止服务
bash scripts/ecs_service.sh stop

# 查看服务日志（最近120条）
bash scripts/ecs_service.sh logs

# 查看完整实时日志
ssh -p <ECS_SSH_PORT> <ECS_USER>@<ECS_HOST> "journalctl -u deepanalyze-api -f"
```

---

## 详细配置步骤

### 步骤 1: 配置部署环境

创建 `scripts/deploy.ecs.env` 文件：

```bash
# ECS 服务器配置
ECS_HOST=your-ecs-ip-address          # 例: 39.97.253.10
ECS_USER=root                         # SSH 登录用户
ECS_SSH_PORT=22                       # SSH 端口
ECS_SSH_KEY_PATH=/path/to/ssh/key    # SSH 密钥路径（可选）

# 远程部署配置
REMOTE_BASE_DIR=/opt/deepanalyze       # 远程安装根目录
REMOTE_SERVICE_NAME=deepanalyze-api    # Systemd 服务名称
REMOTE_API_PORT=8420                   # API 端口
REMOTE_FILE_PORT=8421                  # 文件服务端口
REMOTE_MODEL_API_BASE=http://127.0.0.1:8000/v1  # 本地或远程模型 API

# CORS 和网络配置
REMOTE_CORS_ALLOW_ORIGINS=https://rainforgrain.top,https://rainforgrain.top:8420

# 运行用户（可选）
REMOTE_RUN_USER=root
REMOTE_RUN_GROUP=root
```

### 步骤 2: 验证本地环境

确保已安装所需工具：

```bash
git --version
ssh -V
rsync --version
python3 --version
```

### 步骤 3: 执行部署

```bash
# 标准部署（首选）
bash scripts/deploy_ecs.sh

# 部署后输出示例
# ✓ 代码已推送到 ECS: /opt/deepanalyze/releases/20260507143022-abc1234
# ✓ 虚拟环境已创建: /opt/deepanalyze/venv
# ✓ 依赖已安装
# ✓ Systemd 服务已配置: deepanalyze-api
# ✓ 服务已启动
# ✓ API 健康检查通过: http://39.97.253.10:8420/api/health
```

---

## 服务管理操作

### 查看服务状态

```bash
bash scripts/ecs_service.sh status

# 输出示例
# ● deepanalyze-api.service - DeepAnalyze API Server
#    Loaded: loaded (/etc/systemd/system/deepanalyze-api.service; enabled; vendor preset: disabled)
#    Active: active (running) since Wed 2026-05-07 14:30:22 UTC; 2h 15min ago
#    Main PID: 12345 (python)
```

### 重启服务

```bash
bash scripts/ecs_service.sh restart

# 常见场景：
# - 更新部署代码后重启
# - 修改配置文件后重启
# - 服务异常时重启
```

### 停止服务

```bash
bash scripts/ecs_service.sh stop

# 使用场景：
# - 进行系统维护
# - 更新操作系统
# - 释放 8420 端口以进行其他操作
```

### 查看日志

```bash
# 查看最近120条日志
bash scripts/ecs_service.sh logs

# 查看特定时间范围的日志
ssh -p 22 root@<ECS_HOST> "journalctl -u deepanalyze-api --since '2 hours ago'"

# 实时跟踪日志
ssh -p 22 root@<ECS_HOST> "journalctl -u deepanalyze-api -f"

# 查看错误日志
ssh -p 22 root@<ECS_HOST> "journalctl -u deepanalyze-api -p err"
```

---

## 故障排查

### 问题 1: 服务无法启动

```bash
# 1. 检查服务状态
bash scripts/ecs_service.sh status

# 2. 查看最近的日志
bash scripts/ecs_service.sh logs

# 3. SSH 到服务器检查依赖
ssh root@<ECS_HOST>
source /opt/deepanalyze/venv/bin/activate
python -m py_compile API/main.py

# 4. 检查端口占用
ss -tlnp | grep 8420

# 5. 重启服务
sudo systemctl restart deepanalyze-api
```

### 问题 2: 无法连接 API（HTTP 连接失败）

```bash
# 1. 检查服务是否运行
bash scripts/ecs_service.sh status

# 2. 检查端口开放情况
ssh root@<ECS_HOST>
curl -v http://127.0.0.1:8420/api/health

# 3. 检查防火墙规则
sudo firewall-cmd --list-ports
sudo firewall-cmd --add-port=8420/tcp --permanent
sudo firewall-cmd --reload

# 4. 检查安全组（如使用阿里云 ECS）
# 在 ECS 控制台确保 8420 端口入站规则已配置
```

### 问题 3: 内存或 CPU 占用过高

```bash
# 查看进程状态
ssh root@<ECS_HOST>
ps aux | grep python

# 查看实时资源占用
top -p $(pidof python)

# 重启服务释放资源
bash scripts/ecs_service.sh restart
```

### 问题 4: 模型加载超时或无法连接

```bash
# 检查模型 API 配置
ssh root@<ECS_HOST>
curl -s http://127.0.0.1:8000/v1/models || echo "本地 vLLM 无法连接"

# 检查后端模型配置
grep -i "model\|vllm" /opt/deepanalyze/current/API/config.py

# 查看环境变量设置
echo $DEEPANALYZE_DEFAULT_MODEL_BASE_URL
echo $DEEPANALYZE_DEFAULT_MODEL_NAME
```

---

## 维护操作

### 更新代码并重新部署

```bash
# 1. 在本地提交代码
git add -A
git commit -m "feat: your feature"
git push origin dev-exploration

# 2. 执行部署
bash scripts/deploy_ecs.sh

# 3. 验证部署
bash scripts/ecs_service.sh status

# 4. 检查日志确认无错误
bash scripts/ecs_service.sh logs
```

### 查看部署历史

```bash
ssh root@<ECS_HOST>
ls -lha /opt/deepanalyze/releases/
```

### 回滚到上一版本

```bash
ssh root@<ECS_HOST>

# 1. 查看现有版本
ls -lha /opt/deepanalyze/releases/ | tail -5

# 2. 更新符号链接
cd /opt/deepanalyze
ln -sf releases/<previous-release-id> current

# 3. 重启服务
sudo systemctl restart deepanalyze-api

# 4. 验证
systemctl status deepanalyze-api
```

---

## 监控和告警

### 定期健康检查

```bash
# 创建 cron 任务进行每小时健康检查
# 编辑 /etc/crontab:
0 * * * * root curl -s http://127.0.0.1:8420/api/health || systemctl restart deepanalyze-api
```

### 监控磁盘空间

```bash
ssh root@<ECS_HOST>

# 检查磁盘使用
df -h /opt/deepanalyze

# 清理旧版本（保留最近 3 个）
cd /opt/deepanalyze/releases
ls -t | tail -n +4 | xargs rm -rf
```

### 监控日志大小

```bash
ssh root@<ECS_HOST>

# 检查 journal 日志大小
journalctl -u deepanalyze-api --disk-usage

# 清理旧日志（保留最近 7 天）
journalctl -u deepanalyze-api --vacuum-time=7d
```

---

## 性能优化

### 调整 API 工作进程数

编辑 systemd 服务文件：

```bash
sudo nano /etc/systemd/system/deepanalyze-api.service
```

修改 ExecStart 行：

```ini
ExecStart=/opt/deepanalyze/venv/bin/python -m uvicorn API.main:app \
  --host 0.0.0.0 --port 8420 --workers 4
```

然后重启：

```bash
sudo systemctl daemon-reload
sudo systemctl restart deepanalyze-api
```

### 启用 HTTPS 8420 端口

```bash
bash scripts/deploy_ecs_with_https.sh
```

此脚本将：
- 配置 nginx 作为反向代理
- 设置 SSL 证书
- 将 8420 HTTPS 流量转发到本地 API

---

## 常见命令速查表

| 操作 | 命令 |
|------|------|
| 查看状态 | `bash scripts/ecs_service.sh status` |
| 重启服务 | `bash scripts/ecs_service.sh restart` |
| 停止服务 | `bash scripts/ecs_service.sh stop` |
| 查看日志 | `bash scripts/ecs_service.sh logs` |
| 部署代码 | `bash scripts/deploy_ecs.sh` |
| 部署+HTTPS | `bash scripts/deploy_ecs_with_https.sh` |
| SSH 登录 | `ssh -p 22 root@<ECS_HOST>` |
| 检查端口 | `ss -tlnp \| grep 8420` |
| 测试 API | `curl http://<ECS_HOST>:8420/api/health` |

---

## 联系支持

如遇到问题，请检查：

1. `/opt/deepanalyze/current/` - 当前部署目录
2. `/opt/deepanalyze/releases/` - 版本历史
3. `journalctl -u deepanalyze-api` - 系统日志
4. `REMOTE_CORS_ALLOW_ORIGINS` - CORS 配置是否正确
5. 防火墙规则和安全组规则是否放开端口

---

**最后更新**: 2026-05-07  
**版本**: v1.1.21  
**维护者**: DeepAnalyze 开发团队
