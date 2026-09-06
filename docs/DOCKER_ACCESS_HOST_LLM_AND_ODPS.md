# Docker 容器访问「宿主机大模型」与「阿里云 ODPS」配置指南

> 适用环境：麒麟 V10 SP1（aarch64）+ Docker 运行 DeepAnalyze（观雨）。
> 配合《KYLIN_V10_SP1_AARCH64_DEPLOYMENT_GUIDE.md》使用，本文只讲「大模型」和「ODPS」两个外部依赖的打通方法。

---

## 0. 一图看懂结论（先记住这两条）

| 要访问的目标 | 目标在哪 | 是否需要访问宿主机 | 核心配置 |
| --- | --- | --- | --- |
| **大模型**（Ollama / vLLM / llama.cpp 等） | 宿主机本机 | ✅ **是** | baseUrl 写 `http://host.docker.internal:<端口>/v1`，且大模型服务必须监听 `0.0.0.0` |
| **阿里云 ODPS（MaxCompute）** | 阿里云云端 | ❌ **否** | 填 `endpoint + project + AccessKey`，容器能出网即可 |

**最容易踩的两个坑：**
1. 大模型在宿主机时，容器里写 `localhost` 指向的是**容器自己**，不是宿主机。
2. 大模型服务（尤其 Ollama）默认只监听 `127.0.0.1`，即使地址写对了，容器也连不上。

---

## 1. 访问宿主机上的大模型

### 1.1 原理：为什么不能用 `localhost`

DeepAnalyze 的大模型请求是由**容器内后端**（`demo/chat/backend.py`）发出的，不是浏览器发出的。后端会用你在「系统设置 → 模型」里填的 `baseUrl` 动态创建 OpenAI 客户端去请求模型：

```python
runtime_client = openai.OpenAI(base_url=normalized["baseUrl"], ...)
```

所以这个 `baseUrl` 是在**容器网络命名空间里**解析的：
- 写 `http://localhost:11434/v1` → 解析到**容器自身**，容器里并没有 Ollama，必然连接失败；
- 写 `http://host.docker.internal:11434/v1` → 解析到**宿主机**，才能连上宿主机上的大模型。

> 补充：观雨默认的 `baseUrl` 是 `http://localhost:8000/v1`（对应 MLX 本地模型），这只在「模型就在容器内」时才成立。你的大模型在宿主机，必须改地址。

### 1.2 前提一：容器能解析 `host.docker.internal`

观雨镜像的启动脚本已内置 `--add-host=host.docker.internal:host-gateway`。如果你手动 `docker run`，务必带上：

```bash
docker run -d \
  --name deepanalyze \
  --add-host=host.docker.internal:host-gateway \
  -p 18400:4000 -p 18200:8200 -p 18100:8100 \
  -v /opt/deepanalyze/data:/app/data \
  deepanalyze-local:2.0.23
```

验证（在容器内执行）：

```bash
docker exec deepanalyze getent hosts host.docker.internal
# 预期输出类似：172.17.0.1  host.docker.internal
```

### 1.3 前提二：大模型服务必须监听 `0.0.0.0`（而不是 `127.0.0.1`）

这是最容易被忽略的一步。先在**宿主机**上确认监听地址：

```bash
ss -tlnp | grep -E '11434|8000|8080|1234|9997'
```

- 看到 `127.0.0.1:11434` → ❌ 只监听本机回环，容器永远连不上，需要改；
- 看到 `0.0.0.0:11434` 或 `*:11434` → ✅ 正确，容器可访问。

**常见服务的监听配置修正：**

| 服务 | 默认端口 | 让它监听 0.0.0.0 的方法 |
| --- | --- | --- |
| Ollama | 11434 | 环境变量 `OLLAMA_HOST=0.0.0.0:11434` 后重启；systemd 用户：`systemctl edit ollama` 加 `[Service]` 段 `Environment="OLLAMA_HOST=0.0.0.0:11434"` |
| vLLM | 8000 | 启动参数 `--host 0.0.0.0 --port 8000`（默认即 0.0.0.0） |
| llama.cpp server | 8080 | `--host 0.0.0.0 --port 8080` |
| LM Studio | 1234 | 设置里勾选「Serve on Local Network」 |
| Xinference | 9997 | `xinference-local --host 0.0.0.0 --port 9997` |
| LocalAI | 8080 | 默认 0.0.0.0，无需改 |

### 1.4 在观雨里填写 baseUrl（两种方式）

**方式 A（推荐）：前端「系统设置 → 模型」里改**

打开观雨前端（宿主机浏览器访问 `http://<宿主机IP>:18200`）→ 系统设置 → 模型，把 baseUrl 填成宿主机地址：

| 宿主机大模型服务 | baseUrl 应填写（注意结尾 `/v1`） |
| --- | --- |
| Ollama | `http://host.docker.internal:11434/v1` |
| vLLM | `http://host.docker.internal:8000/v1` |
| llama.cpp server | `http://host.docker.internal:8080/v1` |
| LM Studio | `http://host.docker.internal:1234/v1` |
| Xinference | `http://host.docker.internal:9997/v1` |
| LocalAI | `http://host.docker.internal:8080/v1` |

模型名（model）填该服务里实际加载的模型名（Ollama 用 `ollama list` 查看，vLLM 用启动参数里的模型名）。

**方式 B：环境变量（作为默认值）**

在启动容器的 `docker run` 里覆盖默认模型地址：

```bash
-e DEEPANALYZE_DEFAULT_MODEL_BASE_URL=http://host.docker.internal:11434/v1 \
-e DEEPANALYZE_DEFAULT_MODEL_NAME=qwen2.5:14b \
```

> 前端 UI 里配的值优先级更高；两者都不改时才会用到默认的 `localhost:8000/v1`。

### 1.5 验证大模型连通性

**在宿主机**先确认大模型服务正常：

```bash
curl http://127.0.0.1:11434/v1/models   # Ollama
```

**在容器内**确认能通过 `host.docker.internal` 连到宿主机：

```bash
docker exec deepanalyze curl -s http://host.docker.internal:11434/v1/models
```

容器内返回模型列表 JSON，即打通成功。之后在观雨前端点「测试连接」应能通过。

---

## 2. 访问阿里云 ODPS（MaxCompute）

### 2.1 原理：ODPS 是云端服务，不需要访问宿主机

ODPS 跑在阿里云，容器通过 **endpoint（HTTP 域名）** 直接访问，与宿主机无关。容器走 Docker 默认桥接 NAT 出网即可，**不需要** `host.docker.internal`、也**不需要** `--network host`。

只要宿主机（麒麟服务器）本身能访问到阿里云，容器就能访问。容器出网时的源 IP 会变成宿主机 IP。

### 2.2 第一步：选对 Endpoint（公网 / VPC）

在观雨「数据库 → 添加数据源 → MaxCompute / ODPS」里，`host` 字段填的就是 Endpoint。

**① 一般内网服务器（能上公网）→ 用公网 Endpoint：**

```
https://service.cn-hangzhou.maxcompute.aliyun.com/api
```

把 `cn-hangzhou` 换成你的 region（见下方对照表）。

**② 宿主机在阿里云 ECS 内网 / 有专线·VPN·云企业网打通 → 可用 VPC Endpoint：**

```
http://service.cn-hangzhou.maxcompute.aliyun-inc.com/api
```

VPC Endpoint 走阿里云内网、不产生公网流量，速度更快也更安全，但要求宿主机本身就在阿里云 VPC 网络内。

**常见 region 对照表：**

| 地域 | region 值 | 公网 Endpoint |
| --- | --- | --- |
| 华东1 杭州 | `cn-hangzhou` | `https://service.cn-hangzhou.maxcompute.aliyun.com/api` |
| 华东2 上海 | `cn-shanghai` | `https://service.cn-shanghai.maxcompute.aliyun.com/api` |
| 华北2 北京 | `cn-beijing` | `https://service.cn-beijing.maxcompute.aliyun.com/api` |
| 华南1 深圳 | `cn-shenzhen` | `https://service.cn-shenzhen.maxcompute.aliyun.com/api` |
| 西南1 成都 | `cn-chengdu` | `https://service.cn-chengdu.maxcompute.aliyun.com/api` |
| 华北3 张家口 | `cn-zhangjiakou` | `https://service.cn-zhangjiakou.maxcompute.aliyun.com/api` |
| 中国香港 | `cn-hongkong` | `https://service.cn-hongkong.maxcompute.aliyun.com/api` |
| 新加坡 | `ap-southeast-1` | `https://service.ap-southeast-1.maxcompute.aliyun.com/api` |

### 2.3 第二步：观雨界面字段对照

观雨数据源对话框里「MaxCompute / ODPS」的字段与实际含义一一对应如下（后端 `_build_maxcompute_client` 的映射）：

| 观雨界面字段 | 实际含义 | 是否必填 | 填写示例 |
| --- | --- | --- | --- |
| **主机 / Host** | ODPS Endpoint | ✅ 必填 | `https://service.cn-hangzhou.maxcompute.aliyun.com/api` |
| **数据库 / Database** | ODPS Project 名称 | ✅ 必填 | 你的 Project 名（如 `my_project`） |
| **用户名 / User** | AccessKey ID | ✅ 必填 | `LTAI5t...` |
| **密码 / Password** | AccessKey Secret | ✅ 必填 | AccessKey Secret |
| 连接属性 / Properties | 额外选项（`tunnel_endpoint`、`quota_name` 等） | 可选 | `tunnel_endpoint=http://dt.cn-hangzhou.maxcompute.aliyun.com` |
| 使用环境变量凭据 | 用环境变量替代明文 AccessKey | 可选 | 见 2.5 |
| Tunnel Endpoint | 数据上传下载通道地址 | 可选 | `http://dt.cn-hangzhou.maxcompute.aliyun.com` |
| Logview Host | SQL 作业日志查看地址 | 可选 | 一般留空 |
| 配额组 / Quota | 计算配额组名 | 可选 | `quota_nick_name` |

### 2.4 第三步：准备 AccessKey

1. 登录阿里云控制台 → 访问控制（RAM）→ 用户 → 创建/选择用户 → 创建 AccessKey。
2. 复制 **AccessKey ID** 和 **AccessKey Secret**（Secret 只在创建时显示一次，请保存）。
3. 建议用 **RAM 子账号**而非主账号，并只授予该 ODPS Project 所需的最小权限（如 `odps:read` / `odps:write`），定期轮换。

> 安全提醒：AccessKey Secret 相当于密码。若用「明文填写」方式，它会随连接配置保存在观雨后端配置里，请确认后端数据目录的访问权限；更安全的方式见下一节「环境变量凭据」。

### 2.5 可选：用环境变量凭据（避免明文落库）

后端 `_build_maxcompute_client` 支持从环境变量读 AccessKey。在观雨界面勾选「使用环境变量凭据」，并在启动容器时注入：

```bash
docker run -d \
  --name deepanalyze \
  -e ALIBABA_CLOUD_ACCESS_KEY_ID='LTAI5t...' \
  -e ALIBABA_CLOUD_ACCESS_KEY_SECRET='...' \
  ...
```

支持的环境变量名（二选一）：
- `ALIBABA_CLOUD_ACCESS_KEY_ID` / `ALIBABA_CLOUD_ACCESS_KEY_SECRET`
- `ODPS_ACCESS_ID` / `ODPS_ACCESS_KEY`

勾选后即使界面不填 User/Password，后端也会优先从这两个环境变量取值。

### 2.6 可选：Tunnel / Logview / 配额组高级配置

- **Tunnel Endpoint**：涉及把数据「下载到容器内」做分析时用到。公网 `http://dt.cn-hangzhou.maxcompute.aliyun.com`，VPC 内网 `http://dt.cn-hangzhou.maxcompute.aliyun-inc.com`。
- **Logview Host**：查看 SQL 作业执行详情的地址，一般留空用默认即可。
- **配额组（Quota Name）**：多配额项目需指定计算配额，填项目配额的 nick name。

### 2.7 验证 ODPS 连通性

**① 宿主机先验证出网**（能解析并连通阿里云域名）：

```bash
curl -I https://service.cn-hangzhou.maxcompute.aliyun.com/api
# 能返回 HTTP 响应（即使 403/404）说明网络通，DNS 正常
```

**② 容器内验证出网**：

```bash
docker exec deepanalyze curl -I https://service.cn-hangzhou.maxcompute.aliyun.com/api
```

**③ 在观雨前端点「测试连接」**：填入 endpoint / project / AccessKey 后点测试，返回「连接成功」即打通。

---

## 3. 两种场景网络对比（一张表看懂）

| 维度 | 宿主机大模型 | 阿里云 ODPS |
| --- | --- | --- |
| 服务位置 | 宿主机本机 | 阿里云云端 |
| 访问方向 | 容器 → 宿主机 | 容器 → 公网/内网 |
| 需要 `host.docker.internal` | ✅ 需要 | ❌ 不需要 |
| 需要 `--network host` | 可选（用了它 baseUrl 可写 `localhost`） | 不需要 |
| 需要服务监听 0.0.0.0 | ✅ 需要 | 不适用 |
| 需要容器出网 | ❌ 不需要 | ✅ 需要 |
| 关键配置 | `baseUrl=http://host.docker.internal:<port>/v1` | `endpoint + project + AccessKey` |
| 白名单注意 | 无（本机） | 需把宿主机出口 IP 加进 ODPS 项目白名单 |

---

## 4. 常见问题排查

**Q1：容器里 `curl http://host.docker.internal:11434` 连不上，但宿主机 `curl 127.0.0.1:11434` 正常？**
→ 几乎都是大模型服务只监听了 `127.0.0.1`。按 1.3 改成监听 `0.0.0.0` 后重启服务。

**Q2：`host.docker.internal` 解析失败？**
→ 确认启动命令带 `--add-host=host.docker.internal:host-gateway`；老版本 Docker 不支持 `host-gateway` 时，改用宿主机的实际内网 IP，例如 `baseUrl=http://192.168.1.10:11434/v1`。

**Q3：想省事，直接 `--network host` 行不行？**
→ 可以。`--network host` 下容器与宿主机共享网络栈，baseUrl 直接写 `http://localhost:11434/v1` 即可。但注意：此时观雨自身的端口映射（`-p 18400:4000` 等）会失效，容器直接占用宿主机的 `4000/8200/8100`，请确认这些端口在宿主机未被占用。

**Q4：ODPS 测试连接提示「AccessKeyId or AccessKeySecret is invalid」？**
→ 检查 AccessKey 是否复制完整、是否已失效（被禁用/删除）、Secret 是否含空格。用 RAM 子账号时确认已授权。

**Q5：ODPS 公网 Endpoint 连不上 / 超时？**
→ 先确认宿主机 `curl` 公网 Endpoint 是否通；不通说明是宿主机出口网络或防火墙问题，与 Docker 无关。若项目开了 IP 白名单，需把宿主机公网出口 IP 加入白名单。

**Q6：用 VPC Endpoint 连接失败？**
→ VPC Endpoint 只有「宿主机本身在阿里云 VPC 内网」时才可用。普通自有服务器只能用公网 Endpoint，除非通过专线/VPN/云企业网打通了阿里云内网。

**Q7：模型在宿主机能跑，但观雨里 SQL/分析生成报模型连接错误？**
→ 在容器内用 `curl` 实测 baseUrl（1.5 节），确认容器→宿主机→模型服务整条链路通；再确认前端「模型」里的 baseUrl 确实写的是 `host.docker.internal` 而非 `localhost`。
