# 观雨 Docker 镜像迁移指南

本文档说明如何把当前 观雨 本地 Docker 镜像导出为可迁移镜像包，并在另一台机器上直接加载运行。

如果目标环境是安装了 Docker Desktop 的 Windows 电脑，优先使用 `linux/amd64` 镜像包，并按本文第 5.4 节的 PowerShell 步骤启动。

## 1. 目标

本镜像包包含 观雨 `demo/chat` 运行所需的前端、后端、文件服务和导出依赖。

目标环境只需要满足以下条件：

- 已安装 Docker 或 Docker Desktop
- 目标机器架构与镜像包架构匹配，例如 `linux/amd64` 或 `linux/arm64`

除 Docker 外，不需要在目标机器额外安装 Node、Python、R 或报告导出组件。

对 Windows Docker Desktop 而言，镜像仍然是 Linux 容器镜像，不是 Windows Server 容器镜像。

## 2. 镜像默认行为

导出的镜像会保留功能，但不会预装你本机已有的运行态数据：

- 模型 API Key 默认是空的
- 数据库连接配置默认是空的
- 知识库外部连接配置默认是空的
- 登录记录、SQLite 历史记录、`雨途斩棘录` HTML 不会从源机器预灌入目标环境

首次启动后，在系统设置里重新连接模型与业务数据库。离线业务知识库内置于项目，不需要外部知识库或向量服务；隔离网络中的分析模型必须使用可达的内网/本机服务。

新生成的运行脚本会把配置和业务知识库保存到 `deepanalyze-configs` 命名卷。镜像不预装敏感配置，卷则负责保留目标环境后续创建的配置；两者用途不同。

镜像包含 LibreOffice Calc。导入 ET 时，系统优先直接读取；遇到不兼容的 WPS 专有格式，会在容器内自动转换为 XLSX 并继续进行安全解析。转换不调用 LLM 或外网；若 LibreOffice 也无法打开某个专有 ET，文件会保留“需要转换”的失败状态和原因。

## 3. 在源机器导出镜像包

### 3.1 导出当前本机已构建镜像

如果当前机器上的 `deepanalyze-local:<VERSION>` 已经构建完成，可以直接导出：

```bash
bash scripts/package_local_docker_bundle.sh --skip-build
```

### 3.2 按目标架构重新构建并导出

如果目标机器和当前机器架构不同，请按目标架构导出。

导出 Linux x86_64：

```bash
bash scripts/package_local_docker_bundle.sh --platform linux/amd64
```

导出 Linux ARM64：

```bash
bash scripts/package_local_docker_bundle.sh --platform linux/arm64
```

### 3.3 导出结果

默认输出目录：

```bash
exports/docker-bundles/deepanalyze-local-<VERSION>/
```

目录中会包含：

- `deepanalyze-local-<VERSION>-<platform>.tar.gz`：Docker 镜像包
- `deepanalyze-local-<VERSION>-<platform>.tar.gz.sha256`：SHA256 校验文件
- `bundle-metadata.json`：镜像元数据
- `load-and-run.sh`：目标机器加载并启动的辅助脚本
- `load-and-run.ps1`：Windows PowerShell 加载并启动脚本
- `DOCKER_IMAGE_MIGRATION_GUIDE.md`：当前说明文件副本
- `BUSINESS_KNOWLEDGE_GUIDE.md`：离线业务知识库设计、导入与恢复说明

### 3.4 同时携带项目业务知识

在已有知识库的源机器使用：

```bash
bash scripts/package_local_docker_bundle.sh \
  --platform linux/amd64 \
  --knowledge-root demo/chat/configs/rfg/business_knowledge \
  --output-dir exports/docker-bundles/offline-with-knowledge
```

额外生成 `knowledge.sqlite3.gz` 和 `knowledge.sqlite3.gz.sha256`，元数据中记录知识备份文件名。备份采用 SQLite 一致性导出后 gzip 压缩，只包含提取知识和出处，不包含原始附件或账户密钥。`--skip-build` 只能用于已包含此功能的新镜像；目标环境没有网络时，必须提前构建好全部运行依赖。

脚本不会覆盖已有知识备份，请为新的迁移包选择新目录。操作说明见 [项目专用业务知识库设计](项目专用业务知识库设计.md)，迁移包内对应 `BUSINESS_KNOWLEDGE_GUIDE.md`。

## 4. 把镜像包迁移到目标机器

你可以通过以下任一方式传输：

- `scp`
- `rsync`
- 局域网共享目录
- U 盘或移动硬盘

例如：

```bash
scp -r exports/docker-bundles/deepanalyze-local-2.0.11 user@target-host:/opt/deepanalyze-bundle/
```

## 5. 在目标机器加载并启动

进入迁移包目录：

```bash
cd /opt/deepanalyze-bundle/deepanalyze-local-2.0.11
```

### 5.1 校验文件完整性

```bash
shasum -a 256 -c deepanalyze-local-2.0.11-<platform>.tar.gz.sha256
```

### 5.2 加载镜像

```bash
docker load -i deepanalyze-local-2.0.11-<platform>.tar.gz
```

### 5.3 启动容器

```bash
docker rm -f deepanalyze-local >/dev/null 2>&1 || true
docker run -d \
  --name deepanalyze-local \
  -p 18400:4000 \
  -p 18200:8200 \
  -p 18100:8100 \
  --mount type=volume,source=deepanalyze-configs,target=/app/demo/chat/configs \
  deepanalyze-local:2.0.11
```

或者直接运行包里自带的脚本：

```bash
./load-and-run.sh
```

### 5.4 在 Windows PowerShell 中启动

如果目标机器是 Windows Docker Desktop，进入迁移包目录后可以直接执行：

```powershell
Set-Location C:\deepanalyze-bundle\deepanalyze-local-2.0.11
Get-FileHash .\deepanalyze-local-2.0.11-linux-amd64.tar.gz -Algorithm SHA256
docker load -i .\deepanalyze-local-2.0.11-linux-amd64.tar.gz
docker rm -f deepanalyze-local
docker run -d --name deepanalyze-local -p 18400:4000 -p 18200:8200 -p 18100:8100 --mount type=volume,source=deepanalyze-configs,target=/app/demo/chat/configs deepanalyze-local:2.0.11
```

或者直接运行包里自带的 PowerShell 脚本：

```powershell
.\load-and-run.ps1
```

## 6. 启动后访问地址

- 前端：`http://127.0.0.1:18400`
- 后端健康检查：`http://127.0.0.1:18200/health`
- 文件服务：`http://127.0.0.1:18100/`

## 7. 首次使用时你需要做什么

首次进入系统后，请手动完成以下配置：

1. 配置分析模型地址和所需的 API Key；隔离网络使用内网/本机模型
2. 配置业务数据库连接
3. 在“系统设置 → 数据字典 → 离线业务知识库”导入文件，或按下面命令恢复随包知识
4. 只有使用外部知识服务时，才需要额外配置向量模型、解析模型或外部连接

镜像默认不会把源机器上的这些敏感配置带入目标环境。

若包中有 `knowledge.sqlite3.gz`，在包目录运行（将 `rfg` 换成目标账户）：

```bash
shasum -a 256 -c knowledge.sqlite3.gz.sha256
docker cp knowledge.sqlite3.gz deepanalyze-local:/tmp/knowledge.sqlite3.gz
docker exec -w /app/demo/chat deepanalyze-local python -m business_knowledge \
  --root configs/rfg/business_knowledge restore /tmp/knowledge.sqlite3.gz
docker exec -w /app/demo/chat deepanalyze-local python -m business_knowledge \
  --root configs/rfg/business_knowledge stats
```

还原会合并目标知识：完全一致的来源使用备份版本覆盖，同一来源但内容不同则追加为可追溯备份版本。原有 JSON 配置快照不包含这个 SQLite 库；后续备份使用专用“备份离线业务数据知识”功能。

## 8. 常用运维命令

查看容器状态：

```bash
docker ps --filter name=deepanalyze-local
```

查看容器日志：

```bash
docker logs -n 200 deepanalyze-local
```

停止并删除容器：

```bash
docker rm -f deepanalyze-local
```

## 9. 常见问题

### 9.1 登录管理显示 `Failed to fetch`

当前 Docker 镜像已修复此前浏览器误连宿主机旧后端的问题。正常情况下，登录管理应通过同源 `/v1` 代理访问容器内部后端。

如果仍然出现该问题，请检查：

```bash
docker logs -n 200 deepanalyze-local
curl http://127.0.0.1:18200/health
```

### 9.2 目标机器无法启动镜像

优先检查镜像架构是否匹配：

- 如果目标是 x86_64 Linux，请使用 `linux/amd64` 导出的包
- 如果目标是 ARM64 Linux，请使用 `linux/arm64` 导出的包

### 9.3 重建容器后为什么配置没了

请检查是否使用了新版运行脚本或上述 `deepanalyze-configs` 挂载参数。命名卷可在重建容器后保留配置与业务知识，但不能删除该卷，也不能让新容器改用另一个空卷。

旧版无卷容器迁移时，先导出配置和知识，再替换容器。工作区文件、历史记录、报告不全在配置目录，仍需按现有运维流程分别备份/持久化。不要只复制正在运行的知识库主文件而遗漏 WAL，使用专用一致性导出。
