# DeepAnalyze Docker 部署指南

本文档讲解如何把 DeepAnalyze 打包成 Docker 镜像，并在任意一台装有 Docker 的机器上**一键部署、启动、管理**该应用服务。覆盖端口规划、镜像管理、数据持久化、离线/在线分发、常见排障。

> 适用镜像：CPU 全栈镜像（`docker/Dockerfile.local`，推荐，约 3–4GB）与 GPU 镜像（`docker/Dockerfile`，含 vLLM，约 17GB）。
> 应用栈：后端 API（FastAPI，端口 8200）+ 文件服务（8100）+ 前端（Next.js，端口 4000）。CPU 模式下推理走远程 OpenAI 兼容 API，无需本地显卡。

---

## 一、整体架构与端口

| 服务        | 容器内端口 | 默认宿主机端口 | 说明                          |
| ----------- | ---------- | -------------- | ----------------------------- |
| 前端 Web UI | 4000       | 4000           | 浏览器访问入口                |
| 后端 API    | 8200       | 8200           | `/health` 健康检查、业务接口  |
| 文件服务    | 8100       | 8100           | 工作区文件读写                |
| 本地模型 API| 8000       | 8000           | **仅 GPU 镜像** 用（vLLM）    |

所有端口均可在 `deploy.env` 中改为 `宿主机端口:容器端口` 形式自由映射。例如只想对外暴露前端：
```
PORT_FRONTEND="80:4000"
PORT_BACKEND="127.0.0.1:8200:8200"   # 只监听本机
PORT_FILESERVER="127.0.0.1:8100:8100"
```

---

## 二、前置要求

### 目标机器
- **Docker** 20.10+（含 `docker` CLI 与 daemon）。安装：https://docs.docker.com/engine/install/
- **内存** ≥ 4GB（CPU 镜像）；GPU 镜像建议 ≥ 16GB + NVIDIA GPU + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- **磁盘**：CPU 镜像约 4GB，运行时数据另算
- `curl`（健康检查用，多数系统自带）
- 当前用户有 docker 权限（否则用 `sudo`，或 `sudo usermod -aG docker $USER` 后重新登录）

### 打包机器
- 装有 Docker + 本项目源码（即本仓库）
- 联网（首次构建需要拉基础镜像与 apt/npm/pip 依赖）

---

## 三、第一步：在开发机打包镜像

在项目根目录运行 `docker/build_image.sh`：

```bash
# 1) 构建 CPU 镜像（默认，推荐用于通用部署）
bash docker/build_image.sh

# 2) 构建 GPU 镜像（含 vLLM，需要可拉 nvidia/cuda 基础镜像）
bash docker/build_image.sh --gpu

# 3) 构建并导出离线分发包到 dist/（推荐！目标机无需联网）
bash docker/build_image.sh --export

# 4) GPU + 导出
bash docker/build_image.sh --gpu --export

# 5) 不用缓存重建（依赖变动时）
bash docker/build_image.sh --no-cache

# 6) 构建并推送到远程仓库（需先 docker login）
bash docker/build_image.sh --push facdbe/deepanalyze
```

脚本会自动：
- 读取 `VERSION` 文件作为版本号
- 打 tag：`deepanalyze:<版本>-cpu`、`deepanalyze:latest-cpu`、`deepanalyze:latest`
- 注入 OCI label（版本、flavor、git sha、构建时间）

`--export` 会在 `dist/` 生成一个**完整离线分发包**：
```
dist/
├── deepanalyze_<版本>-cpu_<时间>.tar.gz   # 镜像压缩包
├── deepanalyze_<版本>-cpu_<时间>.tar.gz.sha256
├── deploy.sh                              # 一键部署/管理脚本
├── deploy.env.example                     # 环境变量模板
├── DEPLOYMENT_GUIDE.md                    # 本文档
└── MANIFEST.txt                           # 清单
```

> **把整个 `dist/` 目录拷到目标机器即可。** 这是最省心的分发方式。

---

## 四、第二步：在目标机一键部署

### 4.1 离线部署（推荐，目标机无需联网）

把 `dist/` 拷到目标机后：

```bash
cd /path/to/dist

# （可选但建议）校验镜像包完整性
shasum -a 256 -c *.sha256    # macOS
sha256sum -c *.sha256        # Linux

# 复制并编辑配置（按需修改端口、模型 API Key 等）
cp deploy.env.example deploy.env
vi deploy.env

# 一键部署：导入镜像 + 创建容器 + 启动 + 健康检查
bash deploy.sh setup
```

完成后会打印访问地址，例如：
```
========== DeepAnalyze 已启动 ==========
 前端 Web UI : http://192.168.1.20:4000
 后端 API    : http://192.168.1.20:8200/health
 ...
```

### 4.2 在线部署（目标机能联网，从仓库拉取）

若镜像已推送到远程仓库，在目标机准备一个目录，放 `deploy.sh` 与 `deploy.env`，编辑 `deploy.env`：
```
IMAGE_TAG="facdbe/deepanalyze:latest-cpu"
```
然后：
```bash
bash deploy.sh setup
```
脚本发现本地无该镜像、无离线包、且 tag 含 `/` 时，会自动 `docker pull`。

### 4.3 从源码现场构建

在 `deploy.env` 中指向源码目录：
```
BUILD_CONTEXT="/path/to/DeepAnalyze"
```
`setup` 会在没有离线包、也无法 pull 时，自动 `docker build`。

---

## 五、配置详解（deploy.env）

| 变量 | 默认值 | 说明 |
| ---- | ------ | ---- |
| `IMAGE_TAG` | `deepanalyze:latest` | 使用的镜像标签 |
| `CONTAINER_NAME` | `deepanalyze` | 容器名 |
| `RESTART_POLICY` | `unless-stopped` | 重启策略 |
| `PORT_FRONTEND` | `4000:4000` | 前端端口映射 |
| `PORT_BACKEND` | `8200:8200` | 后端端口映射 |
| `PORT_FILESERVER` | `8100:8100` | 文件服务端口映射 |
| `PORT_MODEL` | `8000:8000` | 模型 API 端口（仅 GPU） |
| `DATA_DIR` | 空 | 留空用 Docker 卷；填路径则绑定到该目录 |
| `COMPUTE_BACKEND` | `cpu` | `cpu` 或 `gpu` |
| `MODEL_BASE_URL` | `https://api.openai.com/v1` | 远程模型 API 地址 |
| `MODEL_NAME` | `gpt-5` | 模型名 |
| `MODEL_API_KEY` | 空 | 远程模型 API Key（CPU 推理必填） |
| `TZ` | `Asia/Shanghai` | 时区 |

> **数据持久化**：默认使用 Docker 命名卷 `deepanalyze-data`，对应容器内 `/app/demo/chat`（含数据库、workspace、projects、logs、configs）。若想数据放在宿主机固定位置，设 `DATA_DIR=/opt/deepanalyze-data`。升级镜像不会动数据。

---

## 六、日常管理命令

所有操作都在放 `deploy.sh` 的目录执行：

```bash
bash deploy.sh            # 未安装则 setup，已安装则 start
bash deploy.sh setup      # 部署/重新部署
bash deploy.sh start      # 启动已存在的容器
bash deploy.sh stop       # 停止
bash deploy.sh restart    # 重启
bash deploy.sh status     # 状态 + 端口 + 健康检查 + 数据卷
bash deploy.sh logs       # 查看最近 200 行日志
bash deploy.sh logs -f    # 跟随日志
bash deploy.sh shell      # 进入容器 shell
bash deploy.sh images     # 列出本地 DeepAnalyze 相关镜像
bash deploy.sh clean-images  # 清理悬空镜像
bash deploy.sh upgrade new.tar.gz   # 导入新镜像并热替换容器（数据保留）
bash deploy.sh uninstall  # 删除容器（数据卷默认保留，会二次确认）
```

### 升级到新版本（保留数据）
```bash
# 开发机：bash docker/build_image.sh --export
# 把新 dist/ 拷过来，然后在目标机：
bash deploy.sh upgrade ./deepanalyze_2.0.23-cpu_xxx.tar.gz
```
`upgrade` 会导入新镜像 → 停止并删除旧容器 → 用新镜像重建容器，**数据卷/绑定目录不动**，所以历史数据、数据库、项目都保留。

---

## 七、镜像管理要点

### 查看镜像
```bash
bash deploy.sh images
# 或直接：
docker images deepanalyze*
docker image inspect deepanalyze:latest
```

### 手动打 tag / 重命名
```bash
docker tag deepanalyze:2.0.22-cpu deepanalyze:prod
```

### 导出镜像（手动，不走 build 脚本）
```bash
docker save deepanalyze:latest | gzip > deepanalyze.tar.gz
```

### 导入镜像（手动）
```bash
gunzip -c deepanalyze.tar.gz | docker load
```

### 清理空间
```bash
bash deploy.sh clean-images        # 只删悬空镜像
docker image rm deepanalyze:2.0.21-cpu   # 删指定旧版本
docker system prune -a             # 谨慎：删除所有未被使用的镜像/卷/网络
```

> **建议**：每发一个新版本就保留一个带版本号的 tag（`deepanalyze:2.0.23-cpu`），同时维护 `deepanalyze:latest-cpu` 指向最新。出问题可随时 `docker tag` 回滚到旧版本。

---

## 八、容器内启动流程（了解即可）

镜像入口为 `docker/local-entrypoint.sh`（CPU 版）或 `start_all.sh`（GPU 版），自动完成：

1. 创建 `logs/`、`workspace/`、`projects/` 目录
2. 后台启动 `python backend.py`（监听 8200 + 8100）
3. 轮询 `http://127.0.0.1:8200/health` 直至后端就绪
4. 后台启动 `next start -H 0.0.0.0 -p 4000`（前端）
5. 轮询前端可达后输出 "DeepAnalyze container is ready."
6. 主进程监控两个子进程，任一退出则容器退出（配合 `--restart` 自动恢复）

健康检查端点：**后端 `GET /health` 返回 200 即代表应用正常**。

---

## 九、常见问题排查

### Q1: `bash deploy.sh setup` 报 "未检测到 docker"
→ 安装 Docker 并启动 daemon；或把用户加入 docker 组后重新登录。

### Q2: 端口被占用
`docker run` 会报 `bind: address already in use`。两种处理：
- 改 `deploy.env` 里对应 `PORT_XXX` 到空闲端口，再 `bash deploy.sh uninstall && bash deploy.sh setup`
- 或停掉占用端口的进程：`lsof -iTCP:4000 -sTCP:LISTEN` 查到 PID 后处理

### Q3: 容器起来但 `/health` 不通
```bash
bash deploy.sh logs -f          # 看后端启动日志
bash deploy.sh shell            # 进容器
# 容器内：
curl -v http://127.0.0.1:8200/health
tail -n 100 /app/demo/chat/logs/backend.log
```
常见原因：依赖装失败、数据库迁移失败、模型 API Key 未配（CPU 模式推理时报错，但 `/health` 本身不依赖 Key）。

### Q4: 前端能打开但推理报错（CPU 模式）
→ CPU 模式依赖远程模型 API。确认 `deploy.env` 里 `MODEL_API_KEY` 已填、`MODEL_BASE_URL` 可达。模型 API Key 仅在容器内以环境变量存在，不会写进镜像。

### Q5: 升级后数据还在吗？
在。`upgrade` 只换镜像与容器，数据卷/绑定目录不变。数据库、workspace、projects、configs 都保留。

### Q6: 想完全重置数据
```bash
bash deploy.sh uninstall        # 删容器时选 y 删除数据卷
# 绑定目录模式：手动 rm -rf $DATA_DIR 内容后重新 setup
```

### Q7: GPU 模式容器起不来 / `--gpus all` 报错
→ 宿主机需装 NVIDIA 驱动 + NVIDIA Container Toolkit，并 `sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker`。验证：`docker run --rm --gpus all nvidia/cuda:12.1.0-base-ubuntu22.04 nvidia-smi`。

### Q8: 离线包太大，传输慢
镜像包 `tar.gz` 通常压缩到原大小的 60–70%。可改用 `split` 分卷传输后合并：
```bash
# 发送端
split -b 500M deepanalyze.tar.gz deepanalyze.tar.gz.part_
# 接收端
cat deepanalyze.tar.gz.part_* > deepanalyze.tar.gz
```

---

## 十、快速速查（Cheatsheet）

```bash
# 开发机
bash docker/build_image.sh --export          # 打包 + 导出离线包

# 目标机
cp deploy.env.example deploy.env && vi deploy.env
bash deploy.sh setup                          # 首次部署
bash deploy.sh status                         # 看状态
bash deploy.sh logs -f                        # 看日志
bash deploy.sh stop / start / restart         # 生命周期
bash deploy.sh upgrade new.tar.gz             # 升级
bash deploy.sh uninstall                      # 卸载
```

访问：浏览器打开 `http://<目标机IP>:4000` 即可使用 DeepAnalyze。