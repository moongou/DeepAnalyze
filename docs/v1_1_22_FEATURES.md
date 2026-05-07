# DeepAnalyze v1.1.22 新功能指南

## 概述

此版本添加了启动模式配置和全面的 ECS 部署管理功能。用户现在可以选择"仅 CPU"模式来限制只使用远程 API 模型，同时获得完整的云部署和服务管理指南。

---

## 新功能 1: 启动模式配置

### 什么是启动模式？

在首次打开 DeepAnalyze 应用时，您会看到一个启动配置对话框，提供两种执行模式选择：

#### 模式 1: 自动选择（推荐）
- ✅ 支持本地 vLLM 模型
- ✅ 支持远程 API 模型
- ✅ 系统自动选择最优可用模型
- 适合大多数用户

#### 模式 2: 仅 CPU
- ❌ 禁用本地 vLLM 模型
- ✅ 仅支持远程 API 模型
- ⚠️ 必须在"系统设置"中配置有效的远程模型
- 适合无 GPU 环境或云端部署

### 如何选择启动模式？

1. **首次启动时**：应用会弹出启动配置对话框
   - 选择合适的模式
   - 点击"确认"

2. **修改启动模式**：
   - 打开浏览器开发者工具
   - 在控制台执行：`localStorage.removeItem('startupMode')`
   - 刷新页面后会重新显示启动配置对话框

### CPU 模式下的模型配置

在"仅 CPU"模式下：

1. 您只能选择远程 API 模型，如：
   - OpenAI GPT
   - Claude (Anthropic)
   - Google Gemini
   - DeepSeek
   - 阿里百炼 (Qwen)
   - 智谱 GLM
   - 等其他云 API

2. **必须配置模型才能开始工作**：
   - 如果未配置有效的远程模型，发送消息时会显示错误
   - 在"系统设置 → 模型设置"中选择并配置一个模型
   - 确保提供必要的 API 密钥

3. 系统会在模型预设选择器下显示警告：
   > ⚠️ 仅CPU模式：本地VLLM已禁用，请配置远程API模型

---

## 新功能 2: 服务部署和管理

### 本地开发环境

详见：[本地服务管理指南](LOCAL_SERVICE_MANAGEMENT.md)

快速启动：
```bash
cd /Users/m3max/IdeaProjects/DeepAnalyze
bash start.sh           # 启动所有服务
bash stop.sh            # 停止所有服务
```

### ECS 云部署

详见：[ECS 部署管理指南](ECS_DEPLOYMENT_GUIDE.md)

#### 首次部署
```bash
# 1. 配置部署环境
cp scripts/deploy.ecs.env.example scripts/deploy.ecs.env
# 编辑 scripts/deploy.ecs.env，填入 ECS 服务器信息

# 2. 执行部署
bash scripts/deploy_ecs.sh

# 3. 验证部署
bash scripts/ecs_service.sh status
```

#### 日常服务管理

| 操作 | 命令 |
|------|------|
| 查看状态 | `bash scripts/ecs_service.sh status` |
| 重启服务 | `bash scripts/ecs_service.sh restart` |
| 停止服务 | `bash scripts/ecs_service.sh stop` |
| 查看日志 | `bash scripts/ecs_service.sh logs` |

---

## 工作流示例

### 场景 1: 本地开发（有 GPU/MLX）

```bash
# 1. 首次打开应用 → 选择"自动选择"模式

# 2. 启动本地服务
bash start.sh

# 3. 访问 http://localhost:4000

# 4. 系统会自动检测本地 vLLM 并使用
```

### 场景 2: 云 ECS 部署（无本地 GPU）

```bash
# 1. 配置 ECS 部署
cp scripts/deploy.ecs.env.example scripts/deploy.ecs.env
# 编辑配置文件

# 2. 部署到云
bash scripts/deploy_ecs.sh

# 3. 用户访问时选择"仅 CPU"模式

# 4. 在"系统设置"中配置云模型（如 OpenAI API）

# 5. 开始使用
```

### 场景 3: 服务故障恢复

```bash
# 1. 检查服务状态
bash scripts/ecs_service.sh status

# 2. 查看错误日志
bash scripts/ecs_service.sh logs

# 3. 重启服务
bash scripts/ecs_service.sh restart

# 4. 验证恢复
bash scripts/ecs_service.sh status
```

---

## 技术实现细节

### 前端改动

**新文件**：
- `demo/chat/frontend/components/dialogs/StartupConfigDialog.tsx` - 启动配置对话框

**修改文件**：
- `demo/chat/frontend/components/three-panel-interface.tsx`
  - 添加启动模式状态管理
  - 在初始化时检查和显示启动配置对话框
  - 增强模型验证逻辑
  
- `demo/chat/frontend/components/dialogs/SystemSettingsDialog.tsx`
  - 根据启动模式过滤模型预设
  - 禁用 CPU-only 模式下的本地模型

### 数据持久化

启动模式存储在浏览器 localStorage 中：
```javascript
localStorage.getItem("startupMode")   // "auto" 或 "cpu_only"
```

### 模型验证流程

```
用户点击发送 → 检查 isModelProviderConfigured
  ↓
检查基本配置（baseUrl、model 名）
  ↓
检查 API 密钥（非本地模型需要）
  ↓
检查启动模式（cpu_only 模式禁用本地模型）
  ↓
通过 ✓ → 发送请求
失败 ✗ → 显示错误提示，打开系统设置
```

---

## 常见问题

### Q1: 如何切换启动模式？

A: 清除 localStorage 中的 `startupMode` 键：
```javascript
localStorage.removeItem('startupMode');
// 然后刷新页面
```

### Q2: CPU 模式下如何配置模型？

A: 
1. 右上角点击"⚙ 系统设置"
2. 进入"模型设置"标签
3. 选择一个非本地的模型预设（如 OpenAI、Claude 等）
4. 填入必要的 API 密钥
5. 点击"测试连接"验证
6. 点击"保存配置"

### Q3: 部署到 ECS 后如何管理服务？

A: 使用提供的 `ecs_service.sh` 脚本：
```bash
bash scripts/ecs_service.sh status    # 查看状态
bash scripts/ecs_service.sh restart   # 重启
bash scripts/ecs_service.sh logs      # 查看日志
```

### Q4: 本地启动脚本如何工作？

A: `start.sh` 会按顺序启动：
1. 模型服务（vLLM，端口 8000）
2. 后端（FastAPI，端口 8420）
3. 前端（Next.js，端口 3000）

### Q5: 如何只启动某个组件？

A: 手动启动（参考本地服务管理指南）：
```bash
# 只启动模型服务
source .venv/bin/activate
python -m mlx_lm.server --model DeepAnalyze-8B-MLX-FP16 --port 8000

# 只启动后端
cd API
python start_server.py

# 只启动前端
cd demo/chat/frontend
npm run dev
```

---

## 升级说明

### 从 v1.1.21 升级

**本地环境**：
```bash
git pull origin dev-exploration
npm install  # 如需要
pip install -r requirements.txt  # 如需要
```

**ECS 环境**：
```bash
# 自动处理，只需重新运行部署脚本
bash scripts/deploy_ecs.sh
```

### 向后兼容性

✅ 完全向后兼容，无需迁移
- 现有的模型配置会保留
- 自动选择模式为默认行为
- 首次启动会提示选择模式

---

## 支持和反馈

遇到问题？参考完整指南：

- [本地服务管理指南](LOCAL_SERVICE_MANAGEMENT.md) - 本地开发
- [ECS 部署管理指南](ECS_DEPLOYMENT_GUIDE.md) - 云部署

---

**版本**: v1.1.22  
**发布日期**: 2026-05-07  
**类型**: 功能增强 + 文档完善  
**影响**: 用户界面、配置逻辑、部署流程
