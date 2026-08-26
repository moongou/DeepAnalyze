# 麒麟 V10 SP1（aarch64）离线部署指南 —— DeepAnalyze 观雨

> 适用：银河麒麟 V10（SP1），CPU 架构 **aarch64**（飞腾/鲲鹏等国产 ARM 芯片）。
> 目标：在无外网或外网受限的麒麟机器上用 Docker 部署观雨，并让它能访问宿主机内网中的数据库。

---

## 一、架构与端口规划

观雨容器内有 3 个服务，端口映射规则为 `-p 宿主机端口:容器内端口`：

| 服务 | 容器内端口（固定，勿改） | 默认宿主机端口 | 作用 |
| ---- | ------------------------ | -------------- | ---- |
| 前端 Web UI | 4000 | 18400 | 浏览器访问入口 |
| 后端 API | 8200 | 18200 | 业务接口、`/health` |
| 文件服务 | 8100 | 18100 | 工作区文件读写 |

数据流向：`浏览器 → 宿主机:18400 → 容器:4000（前端）→ 容器:8200（后端）→ SQLite / 外部数据库`。

| 项 | 值 |
| --- | --- |
| 镜像名/标签 | `deepanalyze-local:2.0.23` |
| 目标平台 | `linux/arm64` |
| 离线包 | `deepanalyze-local-2.0.23-linux-arm64.tar.gz` |

---

## 二、前置检查

```bash
uname -m                 # 必须输出 aarch64 或 arm64
cat /etc/kylin-release   # 确认 V10 SP1
docker --version         # 期望 20.10+
```

硬件建议：内存 ≥4GB（推荐 8GB+），磁盘空闲 ≥20GB。

---

## 三、安装 Docker

### 3.1 服务器版（RPM 系，yum/dnf）

```bash
sudo yum install -y docker            # 首选系统自带源
# 若没有，尝试 docker-engine 或配置 docker-ce 官方源后：
sudo yum install -y docker-ce docker-ce-cli containerd.io
```

### 3.2 桌面版（Debian/Ubuntu 系，apt）

```bash
sudo apt-get update
sudo apt-get install -y docker.io
```

### 3.3 启动与免 sudo

```bash
sudo systemctl enable --now docker
sudo systemctl status docker
sudo usermod -aG docker $USER
newgrp docker
docker run --rm hello-world        # 验证
```

> 离线环境：在有网机器下载 aarch64 的 rpm/deb 包，U 盘拷入后 `sudo rpm -ivh *.rpm` 或 `sudo dpkg -i *.deb` 安装。

---

## 四、传输镜像包

```bash
# scp / rsync（rsync 支持断点续传，推荐）
rsync -avP deepanalyze-local-2.0.23-linux-arm64.tar.gz user@<麒麟IP>:/opt/deepanalyze/

# 大文件可拆分传输
split -b 1024M deepanalyze-local-2.0.23-linux-arm64.tar.gz part_
# 麒麟机器合并：
cat part_* > deepanalyze-local-2.0.23-linux-arm64.tar.gz
```

---

## 五、校验与加载

```bash
cd /opt/deepanalyze
sha256sum -c deepanalyze-local-2.0.23-linux-arm64.tar.gz.sha256   # 期望 OK
docker load -i deepanalyze-local-2.0.23-linux-arm64.tar.gz
docker images | grep deepanalyze                                   # 应显示 2.0.23

# 架构自检（应输出 arm64）
docker image inspect deepanalyze-local:2.0.23 --format '{{.Architecture}}'
```

---

## 六、启动容器

```bash
docker run -d \
  --name deepanalyze \
  --restart unless-stopped \
  -p 18400:4000 \
  -p 18200:8200 \
  -p 18100:8100 \
  --add-host=host.docker.internal:host-gateway \
  -v /opt/deepanalyze-data:/app/demo/chat \
  -e TZ=Asia/Shanghai \
  deepanalyze-local:2.0.23
```

关键参数：

| 参数 | 说明 |
| ---- | ---- |
| `-p 18400:4000` 等 | 宿主机端口 → 容器端口映射 |
| `--add-host=host.docker.internal:host-gateway` | **让容器能访问宿主机本机服务**（见第七章） |
| `-v /opt/deepanalyze-data:/app/demo/chat` | 数据持久化，删容器不丢数据 |
| `--restart unless-stopped` | 开机自启、异常自动重启 |

验证：

```bash
docker ps                          # 状态 Up
curl -fsS http://127.0.0.1:18200/health   # 后端健康
curl -fsS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18400/   # 返回 200
```

---

## 七、访问宿主机内网数据库 ⭐

### 7.1 网络原理

默认 bridge 网络下，容器通过 Docker NAT 出网，**容器访问内网其他服务器的流量，源地址会变成宿主机 IP**。因此：

- ✅ 访问**内网其他服务器**上的数据库：默认即可，无需额外配置。
- ⚠️ 访问**宿主机本机**上的数据库：`127.0.0.1` 指向容器自己，需特殊处理。

### 7.2 场景 A：数据库在内网其他服务器

例如 MySQL 在 `192.168.10.50`，观雨在 `192.168.10.60`（麒麟宿主机）。**默认就能连通**，只需满足：

1. 宿主机能访问数据库：

   ```bash
   nc -zv 192.168.10.50 3306     # MySQL；PG 用 5432，Mongo 用 27017
   ```

2. 数据库监听 `0.0.0.0` 或内网 IP（不能只监听 `127.0.0.1`）。
3. 数据库服务器防火墙放行宿主机 IP：

   ```bash
   sudo firewall-cmd --permanent --add-rich-rule='rule family=ipv4 source address=192.168.10.60 port protocol=tcp port=3306 accept'
   sudo firewall-cmd --reload
   ```

容器内自检：

```bash
docker exec -it deepanalyze bash
python3 -c "import socket; socket.create_connection(('192.168.10.50',3306),3); print('OK')"
```

### 7.3 场景 B：数据库在宿主机本机

启动时已加 `--add-host=host.docker.internal:host-gateway`，在观雨里连接本机数据库时，**主机地址填 `host.docker.internal`**，端口不变。

前提：本机数据库监听 `0.0.0.0`（或 Docker 网桥段 `172.17.0.0/16`），并放行防火墙。

**备选：host 网络模式**（数据库只监听 `127.0.0.1` 且不便改监听地址时）：

```bash
docker run -d --name deepanalyze --restart unless-stopped \
  --network host \
  -v /opt/deepanalyze-data:/app/demo/chat \
  -e TZ=Asia/Shanghai \
  deepanalyze-local:2.0.23
```

> host 模式下容器共享宿主机网络栈：容器内 `127.0.0.1` = 宿主机本机；应用端口直接占用宿主机 `4000/8200/8100`，**无需 `-p` 映射**，访问地址变为 `http://<麒麟IP>:4000`。

### 7.4 常见数据库默认端口

| 类型 | 端口 | 类型 | 端口 |
| ---- | ---- | ---- | ---- |
| MySQL/MariaDB | 3306 | Oracle | 1521 |
| PostgreSQL | 5432 | SQL Server | 1433 |
| MongoDB | 27017 | Redis | 6379 |
| GBase 8a | 5258 | MaxCompute/ODPS | 80/443 |

### 7.5 在观雨界面配置数据源

浏览器打开 `http://<麒麟IP>:18400` → 系统设置 → 数据源，填写主机（内网 IP 或 `host.docker.internal`）、端口、账号密码，点「测试连接」。

### 7.6 大模型与阿里云 ODPS 专项配置

- 宿主机上的**大模型**（Ollama / vLLM / llama.cpp 等）：baseUrl 必须写 `http://host.docker.internal:<端口>/v1`（不能写 `localhost`），且服务需监听 `0.0.0.0`。
- 阿里云 **ODPS（MaxCompute）**：云端服务，填 `endpoint + project + AccessKey` 即可，容器能出网就行，无需访问宿主机。

两个场景的完整配置、端口速查、endpoint 对照表与排查，见同目录《DOCKER_ACCESS_HOST_LLM_AND_ODPS.md》。

---

## 八、端口配置详解 ⭐

### 8.1 自定义端口

例如前端改到 `8080`、后端 `9090`、文件 `7070`：

```bash
docker rm -f deepanalyze
docker run -d --name deepanalyze --restart unless-stopped \
  -p 8080:4000 -p 9090:8200 -p 7070:8100 \
  --add-host=host.docker.internal:host-gateway \
  -v /opt/deepanalyze-data:/app/demo/chat \
  -e TZ=Asia/Shanghai \
  deepanalyze-local:2.0.23
```

> 只改左侧宿主机端口，右侧容器内端口 `4000/8200/8100` 固定不变。

### 8.2 仅本机/指定网卡访问

```bash
-p 127.0.0.1:18400:4000              # 仅本机
-p 192.168.10.60:18400:4000          # 仅指定内网 IP
```

### 8.3 防火墙放行（firewalld）

容器端口即使已映射，**防火墙不放行外部仍访问不到**：

```bash
sudo firewall-cmd --permanent --add-port=18400/tcp
sudo firewall-cmd --permanent --add-port=18200/tcp
sudo firewall-cmd --permanent --add-port=18100/tcp
sudo firewall-cmd --reload
sudo firewall-cmd --list-ports        # 验证
```

> 若还套了云平台安全组（阿里云/华为云），需在控制台同步放行。

### 8.4 端口冲突

```bash
sudo ss -lntp | grep 18400            # 查看占用
# 处理：改映射端口（见 8.1）或停掉占用进程
```

---

## 九、验证部署

```bash
docker ps
curl -fsS http://127.0.0.1:18200/health
curl -fsS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18400/    # 200
# 局域网另一台机器浏览器打开 http://<麒麟IP>:18400
```

---

## 十、日常运维

```bash
docker logs -f deepanalyze                 # 实时日志
docker exec -it deepanalyze bash           # 进入容器
docker stop/start/restart deepanalyze
docker stats deepanalyze                   # 资源占用
```

**升级镜像（保留数据）**：`docker load` 新包 → `docker rm -f deepanalyze`（数据目录保留）→ 用新镜像 `docker run`（挂载同一数据目录）。

---

## 十一、麒麟特有注意事项

- **SELinux**：若启用会阻止 `-v` 挂载目录写入。可 `sudo setenforce 0` 临时关闭，或用 `-v /opt/deepanalyze-data:/app/demo/chat:Z` 加标签。
- **架构匹配**：aarch64 镜像（arm64）不能在 x86_64 上运行，反之亦然。
- **podman**：麒麟可能预装 podman。命令基本兼容，但 `host-gateway` 是 Docker 特性，podman 下改用 `--add-host host.docker.internal:host.containers.internal`。
- **缺 nc/telnet**：可用 `ss`、`curl`、`python3` 替代做连通性测试。

---

## 十二、常见问题

| 现象 | 排查 |
| ---- | ---- |
| `/health` 不通 | `docker logs --tail 100 deepanalyze`；首次启动慢，多等 30–90s；进容器看 `logs/backend.log` |
| 容器反复重启 | 端口冲突 / 挂载目录权限 / 内存不足，`docker logs` 看原因 |
| 观雨测数据库失败但宿主机能连 | 回 7.2：容器内能否连通？数据库监听内网 IP？数据库防火墙放行宿主机 IP？ |
| 本机 `127.0.0.1:18400` 通、外部不通 | 防火墙/安全组未放行，回 8.3 |
| 内存不足 OOM | `docker stats`；`docker update --memory 6g deepanalyze` |

---

## 十三、速查表

```bash
# 安装
uname -m
sudo yum install -y docker && sudo systemctl enable --now docker

# 部署
cd /opt/deepanalyze
sha256sum -c deepanalyze-local-2.0.23-linux-arm64.tar.gz.sha256
docker load -i deepanalyze-local-2.0.23-linux-arm64.tar.gz

docker run -d --name deepanalyze --restart unless-stopped \
  -p 18400:4000 -p 18200:8200 -p 18100:8100 \
  --add-host=host.docker.internal:host-gateway \
  -v /opt/deepanalyze-data:/app/demo/chat \
  -e TZ=Asia/Shanghai \
  deepanalyze-local:2.0.23

# 防火墙
sudo firewall-cmd --permanent --add-port=18400/tcp
sudo firewall-cmd --permanent --add-port=18200/tcp
sudo firewall-cmd --permanent --add-port=18100/tcp
sudo firewall-cmd --reload

# 验证
curl -fsS http://127.0.0.1:18200/health
# 浏览器打开 http://<麒麟IP>:18400
```
