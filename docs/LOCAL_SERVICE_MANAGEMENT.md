# DeepAnalyze 本地服务管理指南

## 快速命令参考

### 启动完整系统

```bash
cd /Users/m3max/IdeaProjects/DeepAnalyze

# 方式 1: 使用启动脚本（推荐）
bash start.sh

# 方式 2: 手动启动（用于调试）
# 1. 启动 vLLM 模型服务
source .venv/bin/activate
python -m mlx_lm.server --model DeepAnalyze-8B-MLX-FP16 --host 0.0.0.0 --port 8000

# 在新终端窗口：
# 2. 启动 FastAPI 后端
cd API
python start_server.py

# 在新终端窗口：
# 3. 启动前端开发服务器
cd demo/chat/frontend
npm run dev
```

### 停止系统

```bash
bash stop.sh
```

---

## 详细启动步骤

### 依赖项检查

```bash
# Python 版本
python3 --version  # 应该是 3.9+

# 激活虚拟环境
source .venv/bin/activate

# 检查关键依赖
pip list | grep -E "mlx|torch|fastapi|pydantic"
```

### 启动各个组件

#### 1. 启动 vLLM 模型服务（8000 端口）

```bash
source .venv/bin/activate

# 选项 A: 使用 MLX（Apple Silicon）
python -m mlx_lm.server \
  --model DeepAnalyze-8B-MLX-FP16 \
  --host 0.0.0.0 \
  --port 8000

# 或使用 4-bit 量化版本（更快）
python -m mlx_lm.server \
  --model DeepAnalyze-8B-MLX-4bit \
  --host 0.0.0.0 \
  --port 8000

# 选项 B: 使用本地 vLLM（GPU/CUDA）
python -m vllm.entrypoints.openai.api_server \
  --model DeepAnalyze-8B \
  --host 0.0.0.0 \
  --port 8000 \
  --max-model-len 4096

# 测试模型服务是否就绪
curl http://localhost:8000/v1/models
```

#### 2. 启动 FastAPI 后端（8420 端口）

```bash
cd API

# 方式 A: 使用 start_server.py（推荐）
python start_server.py

# 方式 B: 直接使用 uvicorn（用于调试）
python -m uvicorn main:app --host 0.0.0.0 --port 8420 --reload

# 测试后端健康检查
curl http://localhost:8420/api/health
```

#### 3. 启动前端开发服务器（3000 端口）

```bash
cd demo/chat/frontend

# 安装依赖（仅首次需要）
npm install

# 启动开发服务器
npm run dev

# 前端将在 http://localhost:3000 可访问
```

---

## 系统架构

```
┌─────────────────────────────────────────────────────┐
│           浏览器 (http://localhost:3000)             │
├─────────────────────────────────────────────────────┤
│
│  React 前端
│  - 用户界面
│  - 数据源选择
│  - 分析配置
│
└─────────────────────────────────────────────────────┘
         ↕ HTTP/WebSocket
┌─────────────────────────────────────────────────────┐
│    FastAPI 后端 (http://localhost:8420)             │
├─────────────────────────────────────────────────────┤
│
│  API 路由
│  - /api/analyze (分析请求)
│  - /api/health (健康检查)
│  - /api/config/* (配置管理)
│  - /api/marketplace/* (技能市场)
│
└─────────────────────────────────────────────────────┘
         ↕ OpenAI 兼容协议
┌─────────────────────────────────────────────────────┐
│   模型服务 (http://localhost:8000/v1)               │
├─────────────────────────────────────────────────────┤
│
│  MLX / vLLM
│  - /v1/models (列表模型)
│  - /v1/chat/completions (聊天完成)
│  - /v1/embeddings (向量化)
│
└─────────────────────────────────────────────────────┘
```

---

## 故障排查

### 问题 1: vLLM 模型加载超时

```bash
# 原因：模型首次加载需要时间，或内存不足
# 解决方案：

# 1. 使用 4-bit 量化版本（更快，内存占用更少）
python -m mlx_lm.server \
  --model DeepAnalyze-8B-MLX-4bit \
  --host 0.0.0.0 \
  --port 8000

# 2. 增加超时时间
export MLX_LOAD_TIMEOUT=600

# 3. 检查系统内存
free -h
ps aux | grep python
```

### 问题 2: 端口已被占用

```bash
# 查找占用端口的进程
lsof -i :8000   # vLLM 端口
lsof -i :8420   # FastAPI 端口
lsof -i :3000   # 前端端口

# 杀死进程（谨慎使用）
kill -9 <PID>

# 或者使用不同的端口
python -m mlx_lm.server --port 8001
python -m uvicorn API.main:app --port 8421
npm run dev -- --port 3001
```

### 问题 3: 模块导入错误

```bash
# 确保虚拟环境激活
source .venv/bin/activate

# 检查 Python 路径
python -c "import sys; print(sys.path)"

# 验证关键模块
python -c "import mlx_lm; print(mlx_lm.__file__)"
python -c "import fastapi; print(fastapi.__file__)"

# 重新安装依赖
pip install -r requirements.txt
pip install -r requirements_python.txt
```

### 问题 4: 前端无法连接后端

```bash
# 检查 CORS 配置
curl -H "Origin: http://localhost:3000" \
     -H "Access-Control-Request-Method: POST" \
     http://localhost:8420/api/health

# 检查后端环境变量
grep CORS API/config.py

# 查看浏览器控制台的网络请求
# F12 → 网络标签 → 查看 /api/ 请求
```

---

## 环境配置

### 配置文件位置

```bash
# 后端配置
API/config.py           # 核心配置
API/logging_config.py   # 日志配置
.env                    # 环境变量（如果存在）

# 前端配置
demo/chat/frontend/lib/config.ts    # 模型和 API 配置
demo/chat/frontend/next.config.js   # Next.js 配置
```

### 修改模型 API 地址

**方式 1: 后端配置**

编辑 `API/backend.py` 的环境变量部分：

```python
DEEPANALYZE_DEFAULT_MODEL_BASE_URL = os.getenv(
    "DEEPANALYZE_DEFAULT_MODEL_BASE_URL",
    "http://localhost:8000/v1"  # 修改这里
)
```

**方式 2: 前端配置**

编辑 `demo/chat/frontend/lib/config.ts`：

```typescript
const DEFAULT_PROVIDER_BASE_URL =
  process.env.NEXT_PUBLIC_AI_API_URL || "http://localhost:8000/v1";  // 修改这里
```

**方式 3: 运行时环境变量**

```bash
# 启动时设置
export DEEPANALYZE_DEFAULT_MODEL_BASE_URL=http://remote-server:8000/v1
export NEXT_PUBLIC_AI_API_URL=http://remote-server:8000/v1

python -m uvicorn API.main:app --port 8420
cd demo/chat/frontend && npm run dev
```

---

## 开发工作流

### 完整启动流程

```bash
# 1. 进入项目目录
cd /Users/m3max/IdeaProjects/DeepAnalyze

# 2. 激活虚拟环境
source .venv/bin/activate

# 3. 创建 3 个终端窗口

# 终端 1: 启动模型服务
python -m mlx_lm.server --model DeepAnalyze-8B-MLX-FP16 --port 8000

# 终端 2: 启动后端
cd API
python start_server.py

# 终端 3: 启动前端
cd demo/chat/frontend
npm run dev

# 4. 访问应用
# 打开浏览器到 http://localhost:3000
```

### 调试技巧

```bash
# 启用详细日志
export LOG_LEVEL=DEBUG
python -m uvicorn API.main:app --log-level debug

# 启用 API 文档
# 访问 http://localhost:8420/docs 查看自动生成的 API 文档

# 使用 curl 测试 API
curl -X POST http://localhost:8420/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"query": "test", "data_source": "local"}'
```

### 代码修改后重启

```bash
# 前端：自动热重载（无需手动重启）
# 后端：需要手动重启（CTRL+C，然后重新运行）
# 模型：需要完整重启（模型不支持热重载）
```

---

## 常见命令速查表

| 操作 | 命令 |
|------|------|
| 启动所有服务 | `bash start.sh` |
| 停止所有服务 | `bash stop.sh` |
| 启动模型服务 | `python -m mlx_lm.server --model DeepAnalyze-8B-MLX-FP16 --port 8000` |
| 启动后端 | `cd API && python start_server.py` |
| 启动前端 | `cd demo/chat/frontend && npm run dev` |
| 查看模型列表 | `curl http://localhost:8000/v1/models` |
| 健康检查 | `curl http://localhost:8420/api/health` |
| 激活虚拟环境 | `source .venv/bin/activate` |
| 查找占用端口的进程 | `lsof -i :8000` |

---

## 启动/关闭脚本内容

### start.sh

```bash
#!/bin/bash
set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

# 激活虚拟环境
source .venv/bin/activate

# 启动 vLLM
echo "启动模型服务..."
python -m mlx_lm.server --model DeepAnalyze-8B-MLX-FP16 --port 8000 &
sleep 5

# 启动后端
echo "启动 FastAPI 后端..."
cd API
python start_server.py &
sleep 3

# 启动前端
echo "启动前端开发服务器..."
cd ../demo/chat/frontend
npm run dev

wait
```

### stop.sh

```bash
#!/bin/bash
echo "停止所有 DeepAnalyze 进程..."

# 停止 Python 进程
pkill -f "mlx_lm.server" || true
pkill -f "uvicorn" || true
pkill -f "python.*main.py" || true

# 停止 Node.js 进程
pkill -f "next" || true
pkill -f "npm.*dev" || true

echo "所有服务已停止"
```

---

## 版本信息

**当前版本**: v1.1.21  
**支持的 Python**: 3.9+  
**主要依赖**:
- FastAPI 0.100+
- MLX 0.3+
- Pydantic 2.0+
- SQLAlchemy 2.0+

---

**最后更新**: 2026-05-07  
**维护者**: DeepAnalyze 开发团队
