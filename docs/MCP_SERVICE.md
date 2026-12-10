# DeepAnalyze MCP 服务（内网云平台版）

把现有数据分析智能体（`demo/chat/backend.py` 的分析链）以 **MCP 服务**的形式部署到内网云平台，
并通过浏览器管理页完成内网大模型、MaxCompute 数据源与访问令牌的配置。

MCP 服务本身不复制应用逻辑：全部实现位于 `mcp_service/` 与 `packaging/mcp/`，只调用 `backend.py` 里已有的函数，
网页版的用法不因 MCP 服务而改变。mcp.7 起应用新增的“表目录”、mcp.8 起应用新增的“表业务描述”随包带上
（这两个功能本身的代码在 `demo/chat/` 下，说明分别见 [表目录与数据表检索](TABLE_CATALOG.md) 与 [表业务描述](TABLE_DESCRIPTIONS.md)）。

交付形态二选一：**离线安装包**（在主机上原生安装）或 **Docker 镜像**（同一份内容的容器形态），功能相同。

## 组成

```
浏览器（管理网）  ── :8300 ──▶ deepanalyze-mcp（单进程、单端口）
外部 MCP 客户端   ── :8300/mcp ─▶ 同一端点
   /                    管理页（静态文件，全部相对路径，支持任意端口与路径前缀）
   /admin/api/*         管理接口（管理员会话）
   /mcp                 MCP 端点（Streamable HTTP，无状态 JSON 响应，Bearer 令牌）
   /workspace-files/*   报告与图表（令牌或管理员会话）
   /healthz             健康检查

进程内：对 backend 的薄封装（模型/数据源/知识库配置、只读数据工具）
子进程：每次分析一个 analysis_worker，运行 bot_stream；崩溃、超时、取消都不影响服务本体
```

| 目录 | 内容 |
|---|---|
| `mcp_service/` | MCP 服务本体（Python 包）、管理页源码 `web/`、单测 `tests/`、本机启动脚本 `dev.sh` |
| `packaging/mcp/` | 依赖锁、安装/升级脚本模板、构建与包体检脚本、Dockerfile 与镜像构建脚本、演练脚本 |
| `exports/mcp/dist/` | 构建产物：安装包（`.run`、`.tar.gz`）与镜像包（已被 `.gitignore` 忽略） |
| `docs/MCP_SERVICE.md` | 本文档 |

## 数据目录

`数据目录` 是唯一持久化位置：`service/`（设置、令牌、管理员口令、运行记录）、`configs/`、`workspace/`、
`projects/`、`deepanalyze.db`、`logs/`。应用把数据位置写在代码目录下，安装器因此在**每个版本目录内**
建立指向数据目录的链接（`demo/chat/{configs,workspace,projects,deepanalyze.db,logs,temp,…}`），
升级只更换版本目录，数据不搬家，应用代码无需改动。

## 本机开发与测试

```bash
# 独立环境（Python 3.12；项目自带的 .venv 是 3.9 且缺 pyodps/pyarrow，不要用它）
uv venv --python 3.12 .venv-mcp
uv pip install --python .venv-mcp/bin/python --require-hashes \
    -r packaging/mcp/requirements/macos-arm64-cp312.txt
cd mcp_service/web && npm install && npm run build && cd ../..   # 管理页

bash mcp_service/dev.sh            # http://127.0.0.1:8300/ ，数据在 exports/mcp/dev-data
.venv-mcp/bin/python -m unittest discover -s mcp_service/tests -v   # 服务单测与安装脚本的静态检查
(cd mcp_service/web && npm test)                                     # 管理页的单测（地址计算、表描述的纯函数）
```

`dev.sh` 把代码按安装后的目录形态放置到 `exports/mcp/dev-release`（改动即时生效），链接到独立的数据目录，
不改动源码目录，也不触碰 `demo/chat` 下现有的数据；服务需重启才会加载 Python 改动。
首次打开管理页需要一次性设置令牌：启动日志里的 WARNING 行会直接打印它；数据目录下的
`service/setup.token` 是一个 JSON 文件，取其中 `token` 字段的值。`--without-agent` 只启动服务骨架用于排查。
复用本机已有配置：`bash mcp_service/dev.sh --data-dir <仓库>/demo/chat --owner rfg`（不要与本机开发栈同时运行）。

## 管理页

| 视图 | 用途 |
|---|---|
| 概览与接入 | 运行状态、监听端口、外部 MCP 地址与客户端配置示例、磁盘占用 |
| 大模型 | 分析模型与解析模型的 OpenAI 兼容接口（地址、密钥、模型名），连通测试、拉取模型列表 |
| 数据源 | MaxCompute（服务/Tunnel Endpoint、Project、Schema、AK、结果读取方式、Logview Host、连接属性）与其他关系型库；连通测试、表浏览、字段与前 10 行样例。保存的字段与应用（网页版“数据库设置”）完全一致，见下文 |
| 业务知识 | 两块。“离线业务知识库”：统计、单文件导入（不超过 32 MB，只按规则解析；失败时显示应用给出的原因并计入失败数）、检索验证；知识库目录服务账户读写不了时，页面直接说明原因与处理办法。“表业务描述”（mcp.8 起）：上传或粘贴关于数据表的资料，由应用的解析模型整理成每张表的粒度、口径、注意事项与字段释义，查看、确认、关联物理表、导出导入，见 [表业务描述](TABLE_DESCRIPTIONS.md) |
| 访问令牌 | 创建/撤销 MCP 令牌（明文只显示一次，服务端只存哈希）、修改管理员口令 |
| MCP 测试台 | 用官方 TypeScript SDK 经真实协议连接 `/mcp`：逐个调试工具，或发起完整分析并实时查看过程、报告、图表与产物下载 |
| 运行记录 | 历史分析的进度、正式报告、最终答复、原始过程流与产物下载 |
| 服务设置 | 监听地址/端口、独立管理端口、外部访问地址、并发与超时、日志尾部、重启服务 |

MaxCompute 连通测试通过的条件是 `success`、`metadata_readable`、`query_ok` 同时成立（应用后端在 DNS 失败时仍可能返回
`success: true`，页面已按前述条件判定）。

**数据源的字段与应用共用。** 管理页和网页版“数据库设置”读写的是同一份 `database_connections.json`，字段名一致：
MaxCompute 的服务 Endpoint、Project、Access Key ID / Secret 分别记在 `host`、`database`、`user`、`password`，
另有 `tunnel_endpoint`、`logview_host`、`quota_name`、`schema`、`properties`（连接属性，每行 `key=value`）和
`use_instance_tunnel`（结果读取方式：`true` 优先 Tunnel、`false` 仅 Result 接口、不带表示自动）。归一在应用的存储层完成
（`demo/chat/database_connection_store.py`）：mcp.1–mcp.3 的管理页用的是另一套写法（`endpoint`/`project`/`access_id`/`access_key`，
读取方式写在不被应用读取的 `prefer_tunnel` 里），这些旧记录在读取与下次保存时自动转成上面的写法，不需要迁移；
其中明确选过的读取方式（“优先 Tunnel”“仅 Result 接口”）会被带过来并开始生效。关系型数据库两边的字段本来就是同一套。
网页版“使用服务端环境变量凭据”“Endpoint 类型”两项只在网页版里提供，管理页保存时会原样保留。
MCP 工具 `list_data_sources` 对 MaxCompute 仍按 `endpoint` / `project` 表述，对其他库按 `host` / `port` / `database`，都不含凭据。

## MCP 接入

- 端点：`http://<主机>:<端口>/mcp`，请求头 `Authorization: Bearer <令牌>`。
- 传输：Streamable HTTP，无状态、JSON 响应；客户端不需要维护会话标识。
- 长任务采用“立即返回 + 长轮询”，避开各类客户端约 60 秒的默认超时。

整体委托（服务端用已配置的模型与数据源跑原有分析链，结果与原应用一致）：

| 工具 | 说明 |
|---|---|
| `start_analysis` | `question`（必填）、可选 `session_id`/`history`（续聊）、`data_source_ids`（缺省为全部已保存数据源）、`report_types`（`md/pdf/docx/pptx/xlsx`，缺省 `["md","pdf"]`）、`strategy`、`analysis_language`。返回 `run_id` 与 `session_id` |
| `get_analysis_status` | 状态、阶段、任务进度（含待验收、受阻数量）、输出尾部；`wait_seconds` 最长 50 秒。任务进度里另有 `executions_since_progress` 与 `seconds_since_progress`：自上次有任务通过验收或被判定受阻以来连续执行的次数与时长，停滞时 `hint` 会提示可以取消（见下文“实测中确认的行为”） |
| `get_analysis_result` | 最终答复与报告 Markdown（`embed_images` 内嵌图片）、产物清单（格式、大小、哈希） |
| `get_analysis_artifact` | 按 `run_id` 与 `name`/`path` 取回单个文件（base64） |
| `cancel_analysis`、`list_analyses` | 取消、列出运行 |

只读数据工具：`list_data_sources`、`list_tables`（分页/关键字）、`describe_table`（字段/分区/注释，样例 0–10 行）、
`query_data`（单条只读 SQL，默认 1000 行、上限可配置、默认 2 万，120 秒超时）、`search_business_knowledge`
（离线知识条目 `hits`，mcp.8 起同时返回相关的表业务描述 `table_descriptions`）；另有探活工具 `ping`。
所有工具结果都不返回密钥。

典型的调用顺序：`start_analysis` → 循环 `get_analysis_status(wait_seconds=40)` 直到 `status` 为
`completed/failed/cancelled` → `get_analysis_result` → 需要时 `get_analysis_artifact`。

## 离线安装包（麒麟 V10 / 鲲鹏 920 / arm64）

### 构建（联网的构建机）

```bash
.venv-mcp/bin/python packaging/mcp/build_package.py
# 依赖变化后先重建锁：bash packaging/mcp/lock.sh
```

产物在 `exports/mcp/dist/`：`deepanalyze-mcp-<版本>-linux-aarch64.run`（自解压，只依赖 `bash` 与 `tar`）、
等价的 `.tar.gz`，以及各自的 `.sha256`。版本号沿用根目录 `VERSION`，另加 MCP 包修订号
（`mcp_service/__init__.py` 的 `MCP_REVISION`，服务自身有变更时递增）。

包内：独立 CPython 3.12（aarch64，仅依赖 glibc 基础库）、`requirements_python.txt` 过滤 macOS 专用项后的全部依赖
（哈希锁定的 manylinux aarch64 wheel）、应用代码精选副本、MCP 服务、管理页静态文件、字体与封面图。
**不含**模型权重、账号配置、密钥、数据库文件、`node_modules`。

与依赖树本身相关的几个事实：

- `xgboost` 在 Linux 上声明依赖 `nvidia-nccl-cu12`（约 430 MB 的 CUDA 通信库）。目标机为纯 CPU，且现有 Docker 镜像
  本就用 `--no-deps` 安装 xgboost，因此构建时排除该库。
- lightgbm 与 numba 的扩展模块需要 `libgomp.so.1`，各自的 wheel 没有自带，RHEL 8 系的最小系统也不保证预装。
  包内因此提供一份（取自 xgboost wheel 自带的副本，`runtime/lib/compat/`），由启动脚本加入库搜索路径，
  并在服务自行启动时自动重新执行解释器以生效。
- 包内全部二进制为 aarch64，glibc 符号最高 2.28，libstdc++ 最高 GLIBCXX 3.4.22 / CXXABI 1.3.11，
  libgcc 最高 GCC_4.5.0，均在麒麟 V10（glibc 2.28、GCC 8 系运行库）的能力范围内。

构建结束会自动运行包体检（也可单独执行）：

```bash
.venv-mcp/bin/python packaging/mcp/verify_package.py exports/mcp/dist/<包>.tar.gz
```

检查：归档结构与文件清单哈希；二进制架构与 glibc/libstdc++ 符号上限；不含模型权重、账号数据、
`node_modules`、缓存、字节码；不含构建机路径；本机配置中已有的密钥不出现在包内；依赖排除规则生效。
相同输入重复构建得到逐字节一致的 `tar.gz`。

### 安装

从旧版 Docker 容器（非 MCP 版本）切换过来，按《[MCP 切换操作手册](MCP_切换操作手册.md)》一步一步做：
下架旧容器、先试原生安装、验收、通不过再改用 Docker 镜像。

```bash
sudo bash deepanalyze-mcp-<版本>-linux-aarch64.run --port 8300 --data-dir /var/lib/deepanalyze-mcp
bash deepanalyze-mcp-<版本>-linux-aarch64.run --help      # 全部选项
bash deepanalyze-mcp-<版本>-linux-aarch64.run --check     # 传输后先校验完整性
```

安装前会检查并**在任何修改之前**失败：系统架构、glibc 版本、磁盘空间、安装包哈希，以及用随包解释器实际导入
标准库、系统运行库与核心依赖。之后：装入 `releases/<版本>/` → 校正解释器路径配置 → 建立数据链接 →
预编译字节码 → 切换 `current` → 启动并等待 `/healthz`。安装结束时如果还没设置管理员口令，会直接打印一次性设置令牌。

| 场景 | 默认安装目录 | 默认数据目录 | 托管方式 |
|---|---|---|---|
| root 且系统由 systemd 启动 | `/opt/deepanalyze-mcp` | `/var/lib/deepanalyze-mcp` | systemd（系统用户 `deepanalyze-mcp`，开机自启；代码目录对该账户只读） |
| 非 root，或没有 systemd | `~/deepanalyze-mcp` | `<安装目录>/data` | 后台监督进程（异常退出 5 秒后自动拉起） |

常用选项：`--port`、`--host`、`--admin-port`（把管理页单独放到一个端口，主端口只保留 `/mcp` 与 `/healthz`，
便于按网段放行）、`--public-base-url`（经反向代理或端口映射时的外部根地址）、`--prefix`、`--data-dir`、
`--service-mode auto|systemd|launcher`、`--no-autostart`、`--no-start`、`--open-firewall`、`--yes`、`--force`。

端口之后也可以在管理页“服务设置”里修改（需重启服务生效）。firewalld 运行时安装结束会给出放行命令，
只有加了 `--open-firewall` 才会自动放行。SELinux 为 Enforcing 时服务以普通 systemd 服务身份运行；
若站点有额外的自定义策略，需按策略放行端口与数据目录。

```
/opt/deepanalyze-mcp/
  releases/<版本>/     自包含：runtime/（解释器与依赖）demo/chat/ mcp_service/ API/ assets/ web/；只读
  current              指向当前版本；previous 指向上一版本
  bin/deepanalyze-mcp  管理命令（root 安装时另建 /usr/local/bin/deepanalyze-mcp）
  etc/deepanalyze-mcp.env   记录数据目录与托管方式；升级时据此沿用原数据目录
/var/lib/deepanalyze-mcp/
  .deepanalyze-mcp-data      标记文件：卸载时只删除带此标记的数据目录
  service/settings.json  tokens.json  admin.json  setup.token  runs/  cache/
  configs/  workspace/  projects/  deepanalyze.db  logs/mcp-service.log
```

### 运维命令

```bash
deepanalyze-mcp status|start|stop|restart|logs [-f]|versions|rollback|uninstall [--purge]
deepanalyze-mcp doctor                     # 环境、依赖、系统运行库、数据链接、端口
deepanalyze-mcp configure --port 8400      # 修改服务设置（之后 restart）
deepanalyze-mcp token create --name 名称 [--days 90] | list | revoke <ID>
deepanalyze-mcp reset-admin --yes          # 忘记口令时：清除口令并生成新的一次性设置令牌，然后重启服务
deepanalyze-mcp smoke --url http://127.0.0.1:8300/mcp --token <令牌> [--source <数据源ID> --sql "<只读SQL>" --analysis "问题"]
deepanalyze-mcp python 脚本.py             # 用随包解释器执行（可直接 import mcp_service）
```

`uninstall --purge` 只删除带标记文件的数据目录；数据目录位置被误改时不会删除无关目录，会提示人工确认。
systemd 托管时 `start/stop/restart/rollback/uninstall` 需要 root。`configure`、`token`、`reset-admin`、`doctor`
由 root 执行时会自动切换到服务账户（`runuser`），不会在数据目录里留下属于 root、服务自己读不到的文件。

### 升级与回滚

直接运行新版本的安装包即为升级：停止旧服务 → 新版本装入 `releases/<新版本>` → `current` 切到新版、
`previous` 指向旧版 → 启动并等待健康检查。**新版本未通过健康检查时自动回到上一版本**，新版本目录保留供排查
（但不作为回滚目标）。升级前会把 `service/` 下的设置、令牌、管理员口令文件备份到 `service/backups/pre-upgrade-<时间>/`。
`deepanalyze-mcp rollback` 手动切换回上一版本并重启。回滚只切换代码，不会降级数据库结构。

升级时**不需要再写 `--data-dir`**：未给出就沿用上次安装记录的数据目录（`etc/deepanalyze-mcp.env`）。
给出了不同的目录才会切换，并提示原数据不会被自动迁移（迁移步骤见下）。同一版本重复运行安装包会被拒绝，
修复安装用 `--force`，它不会丢失已有的上一版本。

### 更换数据目录

数据目录整体搬迁，不做格式转换（systemd 托管时以下命令都需要 root）：

```bash
deepanalyze-mcp stop
cp -a /var/lib/deepanalyze-mcp /data/deepanalyze-mcp      # 整目录复制，保留权限与隐藏的标记文件
sudo bash deepanalyze-mcp-<版本>-linux-aarch64.run --data-dir /data/deepanalyze-mcp
deepanalyze-mcp status                                        # 确认健康检查通过、数据目录为新位置
```

各版本目录里的数据链接会在每次启动前按当前数据目录校正，所以更换后升级、回滚都可用。确认无误后再删除原目录。

### 构建机上的演练

```bash
bash packaging/mcp/test_package_container.sh exports/mcp/dist/<包>.run [--real]
```

在 glibc 2.28 的 arm64 Linux 容器（RHEL 8 系）里走完：完整性校验 → 安装 → 管理接口与 MCP 工具 →
服务被强杀后自动拉起 → 管理页“重启服务”（监督进程不变、服务进程换新）→ 修改端口 → 升级（不带 `--data-dir`）→
回滚 → 更换数据目录后升级与回滚 → 升级失败自动回滚 → 重复安装保护 → 卸载保护 → 在已有数据目录上重装 → 卸载。
`--real` 会把本机已保存的模型与数据库配置以只读方式交给容器内的服务，提交一次真实分析；判定标准是有已验收的任务、
有成稿的 Markdown 或 PDF 报告并能下载，不以“流程结束”为准。
这只是构建机上的验证，**不能替代麒麟实机验收**。

2026-12-08 的实测结果（修订版 mcp.3）：66 项检查全部通过，总用时约 12 分钟——安装约 25 秒（含字节码预编译与首次启动，
安装后占 2.3 GB）、升级约 30 秒、真实链路约 7 分钟（容器内的服务连接宿主机上的 PostgreSQL 与 DeepSeek，
一次成功，交付 Markdown、PDF 与图表并取回）。mcp.2 当天同样 66 项通过，约 10 分钟。
2026-12-10 的实测结果（修订版 mcp.4）：67 项检查全部通过，总用时约 11.7 分钟（700 秒）——安装约 25 秒、升级约 34 秒、
真实链路约 7 分钟（419 秒，一次成功，交付 Markdown、PDF 与图表并取回）。比 mcp.3 多的一项是
“安装目录内没有独立 API 服务留下的本机运行数据（API/workspace）”。
2026-12-11 的实测结果（修订版 2.1.0+mcp.8）：67 项检查全部通过，总用时约 8.5 分钟（509 秒）——安装约 25 秒、升级约 27 秒、
真实链路约 4.2 分钟（254 秒，一次成功）。这一版起版本号是 `2.1.0+mcp.N`，升级演练用的是 `2.1.0+mcp.9` 变体包。
另在 macOS 上以非 root 身份（bash 3.2）走完 13 项：校验、安装、状态与版本、自检、端到端、管理页“重启服务”、重启、停止、启动、
卸载并确认目录已删除。
管理页在浏览器里核对过容器模式下的显示（概览、服务设置），以及“流程结束但没有执行分析”时运行记录页与测试台的提示。
修订版 mcp.1 时还用浏览器走完过首次设置、模型与数据源配置、令牌创建、测试台（协议连接、`ping`、`query_data`、
发起分析、停止分析）和运行记录（报告、过程流、产物下载）的完整流程，这部分界面此后没有改动。

模型是否交付成稿有随机性（见“实测中确认的行为”）。演练脚本只对两种模型侧的情况——任务计划没通过应用校验、
中途把任务判为受阻而出不成稿——自动再提交一次，并在输出里写明；连通、协议、下载等任何失败都照常判为失败。

systemd 托管模式有单独的演练（首次运行需要联网，用 `ubuntu:24.04` 构建一个带 systemd 的测试镜像）：

```bash
bash packaging/mcp/test_package_systemd.sh exports/mcp/dist/<包>.run
```

以 root 安装后逐项检查：单元注册与开机自启、以专用账户运行、代码目录对运行账户只读、被强杀后由 systemd 拉起、
管理页“重启服务”（systemd 换一个新的主进程）、修改端口、升级、回滚、`systemctl stop` 后由管理命令启动、升级失败自动回滚、
root 用管理命令写数据目录（文件归属仍须是服务账户，命令行创建的令牌能通过 MCP 认证）、卸载并移除单元。
2026-12-08 实测（mcp.3）54 项全部通过，约 2.5 分钟（安装约 22 秒，升级约 31 秒）。
2026-12-10 实测（mcp.4）同样 54 项全部通过，约 2.5 分钟（154 秒；安装约 22 秒，升级约 33 秒）。
2026-12-11 实测（2.1.0+mcp.8）同样 54 项全部通过，约 2.3 分钟（136 秒；安装约 21 秒，升级约 24 秒）。
这套演练发现并修复了一个只在 systemd 模式出现的问题：root 执行 `configure`、`token`、`reset-admin` 时写出的文件
归 root 所有，服务读不到自己的设置，重启后无法启动（安装与升级不受影响，因为安装器最后会把数据目录归还给服务账户）。

《MCP 切换操作手册》第 4 步“把旧版本的配置数据带过来”给出的命令有单独的演练（复用同一个测试镜像）：

```bash
bash packaging/mcp/test_package_carryover.sh exports/mcp/dist/<包>.run [--real]
```

先造一个旧应用形态的账户目录（全是合成数据：模型配置、两个数据源、业务知识库、已确认数据字典、数据源业务记忆、
知识库设置与一条已发布的战法），以 root 安装后逐项检查：停服务，把手册列出的各项复制到数据目录的 `configs/mcp/` 下，
改属主，启动；管理接口列出带入的模型与数据源且密钥被遮蔽，MCP 工具 `list_data_sources` 能列出，MaxCompute 按
服务 Endpoint 与 Project 表述；以服务账户身份读得出模型、数据源、字典、业务记忆和已发布战法；业务知识的统计与检索正确；
之后在页面和命令行继续导入、重复上传不重复入库、坏文件被拒绝并计入失败数、重启后仍在。
另外核对做错时的现象——配置文件复制后忘了改属主（模型页为空，数据源页提示“数据库配置读取失败……未覆盖原配置”，
原文件没有被覆盖）、知识库目录没有改属主（目录不可读、可读但不可写两种）、知识库还不存在时用 root 导入：
服务都照常健康，`doctor` 照常通过，改属主后恢复。2026-12-10 实测（mcp.4）56 项全部通过，约 1 分钟。
2026-12-11 实测（2.1.0+mcp.8）同样 56 项全部通过，约 1 分钟（58 秒）。“读出带入的配置”这一步运行的检查脚本，
从 mcp.8 起同时核对已确认的表业务描述能否按原状态读到，所以项数没有增加。
带 `--real` 时另把本机已保存的模型与数据库配置**按文件**放进旧账户目录再带入（不经管理接口保存）：带入后的模型与
数据源连通测试通过，经 MCP 读表结构并执行只读查询，用带入的配置完成一次分析并取回报告；2026-12-10 实测 66 项
全部通过，约 5.3 分钟（320 秒），真实链路约 4.2 分钟（251 秒，一次成功）。
2026-12-11 实测（2.1.0+mcp.8）66 项全部通过，约 9.7 分钟（584 秒），真实链路约 8.7 分钟（519 秒，一次成功）。
Docker 方式的同样命令在镜像演练里（“带入旧版配置”一段）；非 root 安装的同样步骤没有专门的脚本。
管理页上传后的三种提示（已导入、内容未变化、被拒绝并给出原因）在浏览器里实际操作核对过。

## Docker 镜像

镜像与离线安装包是**同一份内容**：同一个安装包、同一个安装脚本，只是以 container 模式装入镜像。
两种形态任选其一即可，功能与管理页完全相同；镜像适合由云平台按容器调度、不方便在主机上落文件的场景。

| 项 | 约定 |
|---|---|
| 镜像 | `deepanalyze-mcp:<版本>`，linux/arm64。版本里的 `+` 在 Docker 标签里写成 `-`（`2.1.0+mcp.8` 对应标签 `2.1.0-mcp.8`） |
| 基础系统 | `rockylinux:8-minimal`（glibc 2.28，与麒麟 V10 同代）；镜像没有增删任何系统软件包 |
| 容器内（固定） | 代码 `/opt/deepanalyze-mcp`（服务账户只读）、数据 `/data`、端口 8300 |
| 宿主机（自选） | 端口用 `-p 宿主端口:8300`，数据目录用 `-v 宿主机目录:/data` |
| 运行身份 | 容器以 root 启动，入口把挂入的数据目录交给服务账户（UID 10001）后降权运行；宿主机目录用 root 建也可以 |
| 重启 | `--restart unless-stopped`：服务进程崩溃或管理页点“重启服务”由容器内的监督进程拉起（容器不变）；容器进程崩溃或被 OOM 杀掉由 Docker 拉起。`docker stop`、`docker kill` 属于主动停止，不会被自动拉起 |
| 停止 | `docker stop` 先通知服务收尾（进行中的分析会记为已停止），默认等 10 秒后强杀 |
| 健康检查 | 镜像自带，`docker ps` 的 STATUS 出现 `(healthy)` 即可用 |

对外地址与端口由 `-p` 决定，不需要进容器改任何设置：镜像用环境变量把容器内的监听地址与端口固定下来，
管理页里这两项是只读的，并说明原因；经映射端口访问时，页面上的 MCP 地址按浏览器地址自动推导。
容器内执行 `deepanalyze-mcp configure --port`、`start`、`rollback` 会被拒绝，并提示对应的 Docker 做法。

### 安装语句

镜像与离线安装包二选一；不确定先用哪个时，按《[MCP 切换操作手册](MCP_切换操作手册.md)》先试原生安装。

```bash
# 1. 导入镜像（文件名以实际文件为准；输出 Loaded image: deepanalyze-mcp:<版本>，后面用这个版本号）
docker load -i deepanalyze-mcp-2.1.0+mcp.8-docker-linux-aarch64.tar.gz

# 2. 启动：8300 是宿主机端口，/data/deepanalyze-mcp 是宿主机上的数据目录，两者都可以换成别的
docker run -d --name deepanalyze-mcp --restart unless-stopped \
  -p 8300:8300 -v /data/deepanalyze-mcp:/data \
  deepanalyze-mcp:2.1.0-mcp.8

# 3. 取一次性设置令牌，然后在浏览器打开 http://<主机>:8300/ 设置管理员口令
docker exec deepanalyze-mcp deepanalyze-mcp setup-token
```

宿主机上的数据目录及其上级目录不存在时，`docker run -v` 会自动建立（归 root，首次启动时入口把它交给服务账户）。
首次启动要加载分析后端，20–60 秒后 `docker ps` 显示 `(healthy)`。确认：

```bash
docker ps --filter name=deepanalyze-mcp --format '{{.Status}}'     # Up … (healthy)
docker exec deepanalyze-mcp deepanalyze-mcp doctor
```

之后的步骤与离线安装相同：登录管理页 → 配置内网大模型 → 配置 MaxCompute 数据源并做连通测试 →
创建访问令牌。外部 MCP 客户端连 `http://<主机>:<宿主机端口>/mcp`。

### 常用操作

| 操作 | 命令 |
|---|---|
| 日志 | `docker logs -f deepanalyze-mcp` |
| 启停 | `docker stop` / `docker start` / `docker restart deepanalyze-mcp` |
| 管理命令 | `docker exec deepanalyze-mcp deepanalyze-mcp status\|doctor\|token create --name 名称\|reset-admin --yes\|smoke …` |
| 升级 | `docker load -i <新镜像包>`，然后 `docker rm -f deepanalyze-mcp`，再用第 2 步同一条命令、换上新版本号 |
| 回滚 | `docker rm -f deepanalyze-mcp`，用旧版本号执行第 2 步（旧镜像已删除就先重新导入旧镜像包） |
| 备份数据 | 先 `docker stop`，再直接复制宿主机上的数据目录 |
| 卸载 | `docker rm -f deepanalyze-mcp && docker rmi deepanalyze-mcp:<版本>`；需要清除数据时再删除宿主机上的数据目录 |

删除、重建容器都不会动宿主机上的数据目录，所以升级、回滚之后管理员口令、令牌、知识库与历史报告都在。
升级与回滚必须沿用第 2 步里的 `-v` 目录；写成了别的目录会看到一个空的服务（数据并没有丢）。
有分析正在进行时，`docker stop` 默认只等 10 秒就强制结束；想等分析收尾加 `--stop-timeout 120`。

### 运行参数

| 需求 | 写法 |
|---|---|
| 换宿主机端口 | `-p 9000:8300` |
| 平台要求容器监听指定端口（例如 8080） | `-e DEEPANALYZE_MCP_PORT=8080 -p 8300:8080` |
| 经反向代理、带路径前缀对外提供 | `-e DEEPANALYZE_MCP_PUBLIC_BASE_URL=https://mcp.intra.local/da`（也可登录后在“服务设置”里填） |
| 管理页与 /mcp 分端口 | `-e DEEPANALYZE_MCP_ADMIN_PORT=8301 -p 8300:8300 -p 8301:8301` |
| 用 Docker 具名卷 | `-v deepanalyze-mcp-data:/data`（首次使用时自动带入镜像里的初始设置） |
| 时区 | 默认 `TZ=Asia/Shanghai`，用 `-e TZ=<时区>` 覆盖 |
| SELinux 为 Enforcing | `-v /data/deepanalyze-mcp:/data:Z` |

数据目录里的文件属于 UID 10001。以 `--user` 指定其他用户运行时入口不会改动属主：目录对该用户不可写会明确报错退出，
不会带着错误的数据目录继续启动；从备份恢复后若属主变了，以 root 启动一次容器会自动纠正。

### 构建

先构建离线安装包，再构建镜像（需要 Docker；构建上下文在 `exports/mcp/build-cache/docker-context`）：

```bash
.venv-mcp/bin/python packaging/mcp/build_package.py --platform linux-aarch64 --reuse-site --skip-web
.venv-mcp/bin/python packaging/mcp/build_docker.py
```

`build_docker.py` 先核对安装包与当前源码的版本一致，再构建、体检、导出到 `exports/mcp/dist/deepanalyze-mcp-<版本>-docker-linux-aarch64.tar.gz`。
镜像体检检查：架构、版本、服务账户与代码目录权限、数据目录属主、系统软件包清单与基础镜像一致、数据链接、入口、健康检查与端口声明；
导出的归档须带兼容清单（旧版 Docker 靠它导入）。`--base` 可更换基础镜像，`--no-save` 只构建不导出。

### 构建机上的演练（Docker 镜像）

```bash
bash packaging/mcp/test_package_docker.sh exports/mcp/dist/<镜像包>.tar.gz [--docker-version 20.10|24|27] [--real]
```

`--docker-version` 写哪个版本，就用 `docker:<版本>-dind` 镜像里自带的那个 Docker 来跑（可以写到补丁号，例如 `20.10.6`）。

被测的 Docker 运行在特权容器里（Docker-in-Docker），当作麒麟主机的替身，因此导入、端口映射、数据卷的文件归属、
停止信号都是 Linux 上的真实行为。用交付的镜像包走完：`docker load` → `docker run`（宿主机目录由 root 建立）→
健康检查与端口映射 → `setup-token` 与端到端 → 运行身份（1 号进程与服务进程都是服务账户）→ 经映射端口访问时
对外地址的推导与页面设置的只读 → 管理页重启、强杀拉起、`docker stop`/`start` → root 用 `docker exec` 写数据目录
不留下 root 文件 → 孤儿进程回收 → 自定义容器内端口与具名卷 → `--user` 运行 → 换镜像重建（升级、无法启动的镜像、回滚）
→ 重置口令 → 卸载。`--real` 另走一次真实链路（判定标准与离线安装包的演练相同）。

2026-12-08 的实测结果（交付的镜像包 `deepanalyze-mcp:2.0.52-mcp.3`，linux/arm64；构建机是 Apple 芯片 Mac 上的 Docker Desktop）：

| 被测 Docker | 结果 |
|---|---|
| 27.5.1 | 66 项全部通过，约 4.5 分钟（263 秒） |
| 24.0.9 | 66 项全部通过，约 7 分钟（400 秒） |
| 20.10.24（含真实链路） | 67 项全部通过，约 11.5 分钟（684 秒），其中真实链路约 5 分钟（290 秒，一次成功）。mcp.2 当天另有一次运行：67 项通过、约 13 分钟，真实链路约 7 分钟；用月度数量问题的一次也全部通过，真实链路 13 分钟 |
| 19.03.15 | 只验证了导入：`docker load`、标签、架构、入口与端口声明共 4 项通过。19.03 不支持构建机上的 cgroup v2，运行不了容器，脚本以退出码 3 结束 |
| 18.09 | 无法验证：守护进程在 cgroup v2 上启动不了 |

2026-12-10 的实测结果（交付的镜像包 `deepanalyze-mcp:2.0.52-mcp.4`，linux/arm64；同一台构建机）：

| 被测 Docker | 结果 |
|---|---|
| 27.5.1 | 66 项全部通过，约 4.4 分钟（262 秒）；导入 17 秒，启动 6 秒 |
| 24.0.9 | 66 项全部通过，约 6.7 分钟（400 秒）；导入 17 秒，启动 31 秒 |
| 20.10.6（含真实链路） | 67 项全部通过，约 10 分钟（614 秒）；导入 11 秒，启动 31 秒，真实链路约 3.6 分钟（218 秒，一次成功） |

2026-12-11 的实测结果（交付的镜像包 `deepanalyze-mcp:2.1.0-mcp.8`，linux/arm64；同一台构建机）：

| 被测 Docker | 结果 |
|---|---|
| 27.5.1 | 87 项全部通过，约 4.7 分钟（282 秒）；导入 16 秒，启动 6 秒 |
| 24.0.9 | 87 项全部通过，约 8.2 分钟（492 秒）；导入 16 秒，启动 31 秒 |
| 20.10.6（含真实链路） | 88 项全部通过，约 14.2 分钟（852 秒）；导入 10 秒，启动 30 秒，真实链路约 6 分钟（361 秒，一次成功） |
| 20.10.6（另跑一次，不带 `--real`） | 87 项全部通过，约 8.2 分钟（490 秒）；带 `--real` 的那次比它多一项“真实链路” |

比 mcp.4 多的 21 项都与“带入旧版配置”有关：mcp.5 起加进镜像演练的两段——按手册第 4 步的 Docker 命令把旧配置带进来
（12 项：造出旧版账户目录、逐项复制、改属主、管理接口与 MCP 工具读出、以服务账户身份核对、业务知识的统计与检索）、
做错时的现象（8 项：忘了改属主等）——以及“换镜像重建后带入的模型与数据源仍在”（1 项）。其中“以服务账户身份读出带入的配置”
从 mcp.8 起同时核对已确认的表业务描述。

升版本号之前的第一次 mcp.8 演练（`2.0.52+mcp.8`）在这里失败过一项：“带入旧版配置”读出 0 条表描述——Docker 方式的
复制清单（`container_docker_lifecycle.sh` 的 `CARRY_ITEMS`）漏了 `table_descriptions/`，而原生方式的清单（
`config_carry_lifecycle.sh`）已经加了。补上后重新构建为 2.1.0+mcp.8，上表是重新构建后的结果。

`--docker-version` 可以写到补丁号：脚本运行的是 `docker:<版本>-dind` 镜像里自带的那个版本的 Docker。
目标机的 Docker 是 20.10.6，上表最后一行就是按这个版本号原样演练的。
《MCP 切换操作手册》5.3 节可选的 `--add-host=host.docker.internal:host-gateway`（20.10 起才支持）另在 20.10.6 上
单独实测过：容器内把它解析到网桥网关地址，与默认路由一致，可以连通。演练里的 Docker 跑在构建机的
cgroup v2 内核上；目标机多半是 cgroup v1，这一层（以及防火墙、SELinux）只能在实机上确认。

镜像没有用到 20.10 之后才有的 Docker 特性，但麒麟主机上若是 18.09 或 19.03（cgroup v1），运行部分只能按
“目标机验收清单”在实机上确认；先把 `docker version` 的输出发回来，就能判断落在哪一档。

## 目标机验收清单（麒麟实机）

离线安装包：

1. 拷贝后 `bash <包>.run --check` 通过。
2. 安装结束输出“安装完成”，`deepanalyze-mcp status` 显示健康检查通过，`deepanalyze-mcp doctor` 全部通过。
3. 浏览器打开管理页 → 输入安装结束时显示的一次性设置令牌（或 `service/setup.token` 文件里 `token` 字段的值）
   设置口令 → 登录。
4. “大模型”：填写内网接口并通过连通测试。
5. “数据源”：填写 MaxCompute 服务 Endpoint、Tunnel Endpoint、Project、AccessKey，通过连通测试；
   能列出表、查看字段与样例行。私网没有 Tunnel 路由时，把“结果读取方式”改为仅 Result 接口。
6. “访问令牌”：创建令牌。
7. `deepanalyze-mcp smoke --url http://127.0.0.1:<端口>/mcp --token <令牌> --source <数据源ID> --analysis "<问题>"`
   全部通过，取回报告与产物；或在“MCP 测试台”发起同一次分析。问题应当是这个数据源里真实答得出来的。
   自检任何一项失败，退出码都非 0；带 `--analysis` 时除了“分析完成”，还要求“分析实际执行”通过——
   有已验收的任务和产物。流程走完但一个任务都没登记，说明模型给出的任务计划没有通过应用校验（见下一节），
   重新提交或更换分析模型即可，不是安装问题。
8. 从另一台机器用你们实际的 MCP 客户端连接一次。
9. 做一次升级与一次回滚（可用下一个版本的安装包；或至少执行 `deepanalyze-mcp restart` 与 `status`）。
10. （表很多的 MaxCompute 项目）发起一次需要先找表的分析，记下用了多久、答复里有没有“字段名索引仍在后台补齐”的说明；
    过一段时间在“数据源” → “浏览表”里只填一个字段名点“查询”，能列出含这个字段的表，说明索引在补齐。
11. （要用表业务描述）“业务知识” → “表业务描述”上传一份表说明，能整理出描述、确认并对应到物理表；
    再提一个依赖口径的问题，确认分析按描述取数。整理用的模型见《MCP 切换操作手册》5.1 节，操作步骤见其附 D.3。

把 2、5、7 的输出发回即可定位多数问题；日志在 `<数据目录>/logs/mcp-service.log`。

Docker 镜像：第 1 步换成“`docker load -i <镜像包>` 输出 `Loaded image`”，第 2 步换成“按安装语句启动后 `docker ps` 显示
`(healthy)`，且 `docker exec deepanalyze-mcp deepanalyze-mcp doctor` 全部通过”，第 3 步的令牌用
`docker exec deepanalyze-mcp deepanalyze-mcp setup-token` 取得，第 7 步的命令前加 `docker exec deepanalyze-mcp `，
第 9 步换成“删除容器后分别用新、旧版本号重建”，其余各步相同；日志用 `docker logs deepanalyze-mcp`。

## 实测中确认的行为（2026-12-08）

- **流程走完不等于执行了分析。** 应用的任务协议要求模型先给出 `<TaskTree>{"tasks":[…]}</TaskTree>`：子任务用 `children`
  嵌套，验收条件 `requirements` 只写在叶任务上。实测中模型有两次把计划写成了别的形状（父节点带空的 `requirements`、
  子任务写成编号列表；顶层写成了 `nodes`），应用按自身规则在两次无效后结束会话，一个任务都没执行，答复只有系统的
  “部分完成”说明，整个过程约 20 秒。这发生在应用的任务协议内，与安装方式无关：本机网页版的历史记录里也有同样的
  两轮即结束的会话；同一个模型，时有时无（当天出现 2 次，都在下一条所说的那个超出数据范围的问题上）。
  遇到时 `get_analysis_status` 仍是 `completed`，但 `tasks` 为空，`hint` 写明“没有登记任何任务……实际没有执行分析”，
  管理页“MCP 测试台”与“运行记录”同样提示，`smoke` 的“分析实际执行”一项不通过。重新提交，或更换分析模型。
- **数据支持不了的要求会被判为受阻，不出成稿。** 向只含一年数据的测试库提“最近三个有数据年份……三年各月……”时，
  模型执行了元数据探查后把后续任务判为受阻并说明原因（实测两次：一次完成 1/6 项、一次完成 5/7 项），只有过程产物，
  没有 Markdown 或 PDF 报告。所以验收要用数据里真实答得出来的问题，自检也以“有成稿报告”为准，不以“流程结束”为准。
  这也说明先前演练里“真实链路通过”的结论偏松：当时只看了状态，下载到的是过程 CSV。
  换成“2026 年各月报关单数量与覆盖天数”后仍不稳定：应用对月度比较有专门规则（各月覆盖天数不同时月总量不可比，
  须做同天数审查），测试库四个月的覆盖天数是 6/28/31/25 天，模型有时会把后续任务判为受阻，五次里一次没有出成稿
  （另四次 194–797 秒交付了报告）。
  演练因此改用不涉及月度比较的企业排名问题（三次运行都交付了 Markdown、PDF 与条形图）。
- **验收停滞会让分析反复重做同一任务。** 模型给出的任务计划如果把表格类验收条件（`columns`、`min_rows`）
  用在 `.md` / `.pdf` / `.png` 这类文件产物上，应用的验收就无法通过（文档和位图不承载列结构），智能体会每轮重做
  同一任务并重新生成文件。实测的一次运行在第 71 轮自行结束（536 秒），以“部分完成”收尾并如实列出各任务状态，
  报告与图表此前都已生成；应用自身的轮数上限是 100（`backend.py` 的 `MAX_AGENT_ROUNDS`）。这发生在应用的任务协议内，
  网页版同样可能出现，只是网页里可以人工干预验收；MCP 场景无人值守，所以服务把停滞暴露出来：
  `get_analysis_status` 的 `tasks.executions_since_progress` / `seconds_since_progress`，连续执行达到 8 次时在 `hint`
  中提示可以调用 `cancel_analysis` 停止并取回已有产物，管理页测试台同步显示“待验收 / 受阻”数量与该提示。
  **服务不会自动终止分析**，是否停止由调用方决定。
- **产物清单不包含无后缀的辅助脚本。** 应用调用 `markdown2pdf` 等未安装的技能时，会在 `generated/` 下生成同名的
  辅助脚本（每次调用一份），它们不是交付物，`get_analysis_result` 与管理页的产物清单都会略过；文件本身仍留在工作区。
- 分析耗时主要取决于模型。演练现在用的企业排名问题（前 10 家企业的报关单数量与条形图）三次运行都在 247–412 秒内交付了
  Markdown、PDF 与图表；看得到任务计数的一次是 5 项任务里 2 项通过验收。逐轮看过的一次月度数量问题是 35 轮、7 次 SQL、229 秒：4 项任务里 2 项完成，
  另 2 项因模型自己写下的验收条件过不了而被判受阻，答复里如实说明（给 PNG 写了行数条件；给覆盖天数不等的月份写了
  同天数审查），报告与图表在此之前都已生成。早先那个超出数据范围的问题则要 344–683 秒，且不一定出成稿。

当天演练中发现并修复的问题（修复后都已重新打包并回归）：

- 启动器模式与容器模式下，监督进程把服务进程以 0 退出当成“正常停止”：在管理页点“重启服务”会把服务停掉，容器里则是
  整个容器退出后被 Docker 重新拉起。现在除用法错误（64）与配置错误（78）外一律重新拉起，与 systemd 单元的设置一致。
- 容器以 `--user` 指定其他用户、数据目录不可写时，入口先去建链接，抛出的是权限异常堆栈；现在先核对可写性，
  说明原因与处理办法后再退出。
- `smoke` 自检里打印“失败”的检查项不计入返回值和退出码（始终返回成功）。现在任何一项失败都返回非 0，并且带
  `--analysis` 时以“有已验收的任务和产物”为通过标准。
- 原生演练脚本用 `exec` 启动容器，退出时的清理不会执行，临时目录（带 `--real` 时含配置副本）会残留；已改为子进程运行。

修订版 mcp.3 修复的问题（2026-12-08，为切换手册实测“带入旧知识库”时发现；修复后重新打包并回归）：

- 管理页“业务知识 → 上传导入单文件”一定报 500：管理接口调用的桥接方法 `ingest_knowledge` 没有实现
  （之前的演练与单测都没有覆盖这个上传接口）。现在走应用自己的 `ingest_file`；解析失败、需要先转换、超过上限
  都作为请求错误返回应用给出的原因，不再把失败显示成“已导入”。
- 知识库目录服务账户读写不了（典型情况：带入的目录没有改属主）时，三个业务知识接口都返回“服务内部错误”。
  现在说明原因与处理办法。
- 页面写的单文件上限是 50 MB，应用自己的上限是 32 MiB；已统一为 32 MB。

修订版 mcp.4（2026-12-10）。**mcp.1–mcp.3 的安装包与镜像不要再交付**：它们带着构建机上 `API/workspace/` 下的 45 个文件
（独立 API 服务在本机留下的运行数据，都在 `.gitignore` 里：一个含 248 个测试账号及密码哈希的数据库、审计库、
几份很小的测试报告）。都是自动化测试产生的数据，敏感度低，但不该出现在安装包里。mcp.4 的改动：

- 打包不再携带 `API/workspace/`（分析链不读取它；应用后端在去掉它之后照常加载）。包体检新增两条规则：
  `release/API/workspace/**` 一律拒绝；包内任何文件，只要来源文件被 git 忽略，即判不通过（无法用 git 查询时如实写明“未比对”）。
  镜像体检同样检查。对旧的 mcp.3 包运行新体检会列出这 45 个文件并判不通过；mcp.4 的包与镜像经独立扫描，
  与被 git 忽略文件的交集为 0。构建机两个配置目录（应用的 `demo/chat/configs` 与联调用的
  `exports/mcp/dev-data/configs`）的 46 个 JSON 里出现过的 8 个不同密钥值，在安装包解压出的全部 26,091 个文件
  和镜像的整个文件系统里都找不到（包体检之外另做的一次复查；同一方法在放有这些值的对照目录里能找到）。
  安装包的内容：解释器与依赖库约 1.95 GB、字体与封面图约 58 MB、应用代码、MCP 服务、技能树与管理页合计约 3.6 MB；
  没有账号配置、数据库文件、日志、`node_modules` 和 `.git`。应用自己的 `agent_utils.py` 里有一行开发机上的
  字体回退路径（源码原有的回退值，不是数据），随源码原样在包内。
- 数据源字段与应用统一、管理页“结果读取方式”真正生效、表单补上 Logview Host 与连接属性（详见“管理页”一节）。
  `list_data_sources` 对 MaxCompute 仍按 `endpoint` / `project` 表述。
- 实测结果见上文各演练小节的 2026-12-10 记录。

修订版 mcp.5–mcp.8（2026-12-10 至 12-11）。**mcp.8 是第一个基于应用 2.1.0 的修订版**（mcp.1–mcp.7 都基于 2.0.52），
完整版本写作 `2.1.0+mcp.8`；应用版本从 2.0.52 升到 2.1.0 是因为这一版新增了表目录和数据表检索（mcp.7）、表业务描述（mcp.8）两个模块。

- mcp.5：报告里的图片按相对路径、本机绝对路径或旧版本本机地址引用时，管理页显示不出来、经 MCP 取结果也不内嵌；
  现在读取时统一改写为 `/workspace-files/…`（只改写本次会话内确实存在的文件）。文件名里带“%加两位十六进制”的文件
  不再被重复解码而取不到。
- mcp.6：一次分析产出多个 `.md` 时，“正式报告”按应用的收尾规则取与本轮最新 PDF 同名的 Markdown，
  不再取按文件名排序的第一个（那常常是中途另存的结果表）。
- mcp.8：应用新增“表业务描述”（上传 Word、Excel、CSV、文本等资料，由解析模型整理成每张表的粒度、口径、注意事项与
  字段释义，人工确认后在分析时作为关键指导注入），随包带上，说明见 [表业务描述](TABLE_DESCRIPTIONS.md)。MCP 服务自己的变化：
  - 管理页“业务知识”里新增“表业务描述”：上传、粘贴、整理与进度、检索、查看与编辑、确认、关联物理表、删除、导出导入、
    两个开关。管理接口 `GET/POST/PATCH/DELETE /admin/api/descriptions/{路径}` 在进程内转交应用的
    `/api/table-descriptions/*`（带应用自己签发的账户令牌，不经过网络），校验、限额和错误文字只在应用里有一份。
  - `search_business_knowledge` 的返回值多一项 `table_descriptions`；表描述读不到时照常返回知识条目，并用
    `table_descriptions_error` 带回原因。
  - MCP 包不带 LibreOffice：`.et` 资料能直接读的照常整理，读不了的那部分会明确提示先转成 xlsx；PDF 与旧版 `.doc` 本来就不接收。
  - mcp.8（2.1.0+mcp.8）的验证：MCP 单测 48 项、管理页单测 21 项；8 组演练全部通过——原生安装含真实链路 67 项、systemd 托管 54 项、
    带入旧版配置 56 项与含真实链路 66 项、Docker 20.10.6 的 87 项与 88 项、Docker 24.0.9 与 27.5.1 各 87 项（数字与用时见上文各小节）；
    最终镜像的环境自检 39 项、`docker/` 下五个自检脚本（表描述、知识/战法、格式、Parquet、PPTX）通过；用最终镜像起容器，
    表描述的管理接口与 MCP 工具 20 项、管理页浏览器 11 项逐项通过（含容器内经真实解析模型整理）；安装包与镜像经独立扫描，
    没有本机配置里的密钥值，也没有不该分发的文件。应用一侧的回归与真实模型对照见 [表业务描述](TABLE_DESCRIPTIONS.md)。
  - 做这一版时踩过的两个坑：带入清单有三处要一起改（原生与 systemd 方式的 `config_carry_lifecycle.sh`、Docker 方式的
    `container_docker_lifecycle.sh`、切换手册里的三段复制命令），少一处就会在那一处的演练上读不到新带入的目录；
    改过管理页源码要先 `npm run build` 再打包（打包脚本的 `--skip-web` 沿用 `mcp_service/web/dist`）。
- mcp.7：应用新增“表目录”（约两万张表先按字段名初判候选表，再用小查询核对，然后分析）与系统设置里的“数据表检索”，
  随包带上，说明见 [表目录与数据表检索](TABLE_CATALOG.md)。MCP 服务自己的变化：
  - 管理页“浏览表”每页 50 / 200 / 500 可选（默认 200），关键字同时找表名和字段名（按字段名找表只读表目录，不取业务数据）。
  - `query_data` 默认返回 1000 行（原 200），上限可配置，默认 2 万；结果字符上限 200 万。
  - 离线知识检索单次上限 200（原 50）；分析时注入 20 条、6000 字符（原 8 条、2400 字符）。
  - SQL 结果回显列出全部字段，只按宽度调整行数。

## 与原应用的差异（MCP 服务形态下）

- MCP 工具只接收问题、对话历史与数据源 ID：原网页里的本地文件上传、Office 预览、普通聊天、战法库、
  系统设置等界面功能不在 MCP 服务内。
- 不随包提供：R（`Rscript` 缺失时代理会明确失败并改用 Python）、LibreOffice/antiword（旧版 `.doc`、ET 文件导入
  会提示先转换）、pandoc、Graphviz 的 `dot`、Chrome/Chromium。plotly 的静态图片导出（kaleido）依赖浏览器内核，
  未提供时该导出不可用，交互式 HTML 不受影响。
- 业务知识导入在管理页只做规则解析（单个文件不超过 32 MB，与应用自己的上限一致）；大批量资料可用 CLI 导入
  （`python -m business_knowledge … import`，用随包解释器在版本目录下执行；systemd 托管时要以服务账户身份执行，
  不要直接用 root）。旧部署（网页版或旧容器）的账户配置可以按文件复制到数据目录的 `configs/mcp/` 下直接沿用：
  模型配置、数据源、业务知识库、已确认数据字典相关文件、数据源业务记忆和战法库（已发布的战法会作为分析参考）；
  不要带 `case_finding/`、历史会话与任务账本——MCP 版没有这些功能的界面，而案件研究的后台线程还在，带上配置就会照旧运行
  （原因、要带与不要带的清单、命令见切换手册第 4 步）。复制后必须改属主：systemd 托管时 `chown -R deepanalyze-mcp:`，
  容器方式 `chown -R 10001:10001`；不改的话模型页为空、数据源页提示“数据库配置读取失败……未覆盖原配置”。
- 所有令牌默认归属一个内部账户（默认 `mcp`，可在安装时用 `--owner` 指定）。表业务描述与离线业务知识库一样按这个账户保存，
  网页版里其他账户的表描述不会被读到。

## 安全

- 管理页：一次性设置令牌初始化口令（PBKDF2 保存）；登录限速；会话 Cookie 为 HttpOnly、SameSite=Strict，
  HTTPS 下带 Secure；写操作要求 `x-requested-with` 头且同源；页面带 CSP。
- MCP 令牌：`dam_<标识>_<密钥>`，服务端只保存 SHA-256；可命名、可过期、可撤销。
- `/mcp` 与管理会话互不相通；工具结果、管理接口列表都遮蔽密钥（`__KEEP__` 占位符）。
- `/workspace-files/*` 只允许令牌或管理员会话访问，且限定在数据目录的工作区内。
- `/mcp` 始终要求 Bearer 令牌，因此不按主机名做白名单，内网可经任意 IP、主机名或端口访问。
